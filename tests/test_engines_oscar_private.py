"""OSCAR Private motorları (İP-5) için BAĞIMSIZ entegrasyon testleri (D-2).

Kapsam: şablonlar/registry, settings, eşitleme muafiyeti, accepts kuralları (Project dahil), Kurulum tip çıkarımı ve öncelik
sırası, parametre uygulama, Çözüm (seyreltme / özet / hata / iptal), Sonuçlar, sahte modda FFP zinciri ve GERÇEK ikiliyle
(bilesenler/oscar_private/src/*.cpp g++ ile derlenir; derleyici yoksa skip) uçtan uca.

Hiçbir test depo klasörüne yazmaz: tüm dosyalar tmp_path altındadır. İkili yolu MTAGWB_OSCAR_PRIVATE_EXE ile verilir.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, make_cell, make_ctx, settings, write_exe  # noqa: E402

from workbench.core import components_sync as cs  # noqa: E402
from workbench.core import registry as R  # noqa: E402
from workbench.core import settings as S  # noqa: E402
from workbench.core.project import Project  # noqa: E402
from workbench.core.update import Updater  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.engines import oscar_private_common as opc  # noqa: E402
from workbench.engines.base import read_json_atomic  # noqa: E402
from workbench.engines.foamtools import read_counts, write_minimal_polymesh  # noqa: E402
from workbench.engines.results_oscar_private import OscarPrivateResultsEngine  # noqa: E402
from workbench.engines.setup_oscar_private import OscarPrivateSetupEngine  # noqa: E402
from workbench.engines.solution_oscar_private import OscarPrivateSolutionEngine  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
OP_SRC = REPO / "bilesenler" / "oscar_private" / "src"
C = CellType


# =============================================================================================== yardımcılar
STUB = r'''
import json, os, pathlib, sys, time
a = sys.argv[1:]
here = pathlib.Path(__file__).resolve().parent
mode = json.loads((here / "mode.json").read_text()) if (here / "mode.json").exists() else {}
with (here / "calls.jsonl").open("a") as fh:
    fh.write(json.dumps({"argv": a, "cwd": os.getcwd()}) + "\n")
def out(s):
    print(s, flush=True)
if "--check" in a:
    out(mode.get("check_out", "KONTROL TAMAM: stub"))
    sys.exit(mode.get("check_rc", 0))
cf = pathlib.Path(a[0])
case = json.loads(cf.read_text(encoding="utf-8"))
res = cf.parent / case.get("output", {}).get("dir", "results")
res.mkdir(parents=True, exist_ok=True)
n = int(case.get("control", {}).get("iterations", 500))
(here / "iters_seen.txt").write_text(str(n))
beh = mode.get("behavior", "normal")
out("OSCAR Private 0.1.0 (stub)")
out("Vaka: " + str(cf))
if beh == "error_rc1":
    out("HATA: çözüm ıraksadı (NaN/Inf).")
    sys.exit(1)
if beh == "error_summary":
    (res / "summary.json").write_text(json.dumps({"schema": "oscar-private-result/1", "status": "error",
                                                  "message": "ağ okunamadı: stub"}))
    out("HATA: ağ okunamadı: stub")
    sys.exit(1 if mode.get("rc_error", True) else 0)
if beh == "no_summary":
    out("Bitti: 0 iterasyon")
    sys.exit(0)
stops = [cf.parent / "oscar_private.stop", res / "oscar_private.stop"]
sleep = float(mode.get("sleep", 0.0))
status, done = "max_iterations", n
for i in range(1, n + 1):
    out("Iter %6d  Ux %.4e  Uy %.4e  p %.4e  cont %.3e  pIt 3  t %.1fs" % (i, 1.0 / i, 0.5 / i, 2.0 / i, 1e-3 / i, 0.1 * i))
    if sleep:
        time.sleep(sleep)
    if beh != "stubborn" and any(s.exists() for s in stops):
        out("DURDURULDU: kullanıcı isteğiyle %d. iterasyonda" % i)
        status, done = "stopped", i
        break
    if i == mode.get("converge_at", -1):
        out("YAKINSADI: %d iterasyonda tüm kalıntılar ölçütün altında" % i)
        status, done = "converged", i
        break
patches = []
for nm, b in (case.get("boundaries") or {}).items():
    t = b.get("type", "wall")
    if t == "empty":
        patches.append({"name": nm, "type": "empty", "faces": 4, "area": 0.1})
    else:
        patches.append({"name": nm, "type": t, "faces": 4, "area": 0.1, "mass_flow": -0.5 if "inlet" in t else 0.5,
                        "p_avg": 10.0, "T_avg_mass": 301.0, "heat_rate": 2.5})
summ = {"schema": "oscar-private-result/1", "solver": "OSCAR Private", "status": status, "converged": status == "converged",
        "iterations": done, "elapsed_s": 0.25, "residuals": {"Ux": 1e-7, "p": 2e-6, "continuity": 3e-9},
        "mesh": {"cells": 48}, "patches": patches,
        "global": {"inlet_mass_flow": 0.5, "pressure_drop": 12.5, "p_inlet_avg": 12.5, "p_outlet_avg": 0.0,
                   "mass_imbalance_rel": 1e-12},
        "files": {"history": "residuals.csv", "volume": "result.vtu", "boundary": "boundary.vtp"}, "warnings": []}
for f in ("residuals.csv", "result.vtu", "boundary.vtp"):
    (res / f).write_text("x")
(res / "summary.json").write_text(json.dumps(summ))
out("Sonuçlar: " + str(res))
out("Bitti: %d iterasyon, 0.25 s, durum X" % done)
'''

# yama listesi: (ad, foam tipi, yüz sayısı)
PATCHES = [("inlet", "patch", 4), ("outlet", "patch", 4), ("walls", "wall", 8), ("frontBack", "empty", 8)]


def stub_exe(tmp: Path, **mode) -> Path:
    exe = write_exe(tmp / "stub" / "oscar_private", STUB)
    (exe.parent / "mode.json").write_text(json.dumps(mode), encoding="utf-8")
    return exe


def stub_calls(exe: Path) -> list[dict]:
    f = exe.parent / "calls.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []


def tsettings(exe=None, **extra):
    ex = dict(extra)
    if exe is not None:
        ex["oscar_private_exe"] = str(exe)
    return settings(extra=ex)


def mesh_cell(tmp: Path, patches=PATCHES, hints=None, name="mesh"):
    foam = tmp / name
    write_minimal_polymesh(foam, patches, 4)
    ps = [{"name": n, "type": (hints or {}).get(n, "")} for n, _t, _f in patches]
    return make_cell("A2", C.MESH, "polymesher", outputs={"foam_case": str(foam), "patches": ps, "cells": 4})


def run_setup(tmp: Path, mesh, exe, case=None, params=None, wd="setup", inputs=None, log=None):
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": case} if case is not None else {})
    ctx = make_ctx(cell, tmp / wd, inputs=inputs if inputs is not None else [mesh], params=params,
                   tool_settings=tsettings(exe), log=log)
    eng = OscarPrivateSetupEngine()
    return eng, ctx, eng.update(ctx)


def default_bc(vel=1.0):
    return {"boundaries": {"inlet": {"velocity_magnitude": vel}}}


def written_case(res) -> dict:
    return json.loads(Path(res.outputs["case_file"]).read_text(encoding="utf-8"))


def setup_cell_with_case(tmp: Path, case: dict, name="stp"):
    """Kurulum çıktısını taklit eden hücre: <tmp>/<name>/case/{case.json, constant/polyMesh}."""
    cd = tmp / name / "case"
    write_minimal_polymesh(cd, PATCHES, 4)
    (cd / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return make_cell("A3", C.SETUP, "oscar_private_setup", outputs={"case_dir": str(cd), "case_file": str(cd / "case.json")})


BASE_CASE = {"schema": "oscar-private-case/1", "mesh": {"type": "polyMesh", "path": "constant/polyMesh"},
             "physics": {"flow": True, "energy": False}, "fluid": {"rho": 1.0, "mu": 0.01},
             "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 0.1},
                            "outlet": {"type": "pressure-outlet", "pressure": 0.0}, "walls": {"type": "wall"},
                            "frontBack": {"type": "empty"}},
             "control": {"iterations": 25}, "output": {"dir": "results"}}


def run_solution(tmp: Path, setup_cell, exe, st=None, params=None, wd="sol", cancel=None, inputs=None, log=None):
    cell = make_cell("A4", C.SOLUTION, "oscar_private_solution", settings=dict(st or {}))
    ctx = make_ctx(cell, tmp / wd, inputs=inputs if inputs is not None else [setup_cell], params=params,
                   tool_settings=tsettings(exe), cancel=cancel, log=log)
    eng = OscarPrivateSolutionEngine()
    return eng, ctx, eng.update(ctx)


def stop_leftovers(case_dir: Path) -> list[Path]:
    return [p for p in opc.stop_files(case_dir) if p.exists()]


@pytest.fixture(autouse=True)
def _real_engines_by_default(monkeypatch):
    """Başka testlerin sızdırdığı MTAGWB_FAKE_ENGINES, fake=False testlerini sessizce sahteye çevirmesin."""
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)


# =============================================================================================== 1) şablonlar / registry
def test_templates_oscar_private_and_ffp():
    op, ff = R.TEMPLATES["oscar_private"], R.TEMPLATES["fluid_flow_private"]
    assert (op.title, op.group, op.dirname) == ("OSCAR Private Çözücü", R.GROUP_COMPONENT, "OPRV")
    assert op.cells == [C.SETUP, C.SOLUTION, C.RESULTS]
    assert (ff.title, ff.group, ff.dirname) == ("Akış Analizi (OSCAR Private)", R.GROUP_ANALYSIS, "FFP")
    assert ff.cells == [C.GEOMETRY, C.MESH, C.SETUP, C.SOLUTION, C.RESULTS]
    priv = {C.SETUP: "oscar_private_setup", C.SOLUTION: "oscar_private_solution", C.RESULTS: "oscar_private_results"}
    assert {c: op.engine_ids[c] for c in op.cells} == priv
    assert {c: ff.engine_ids[c] for c in (C.SETUP, C.SOLUTION, C.RESULTS)} == priv
    assert (ff.engine_ids[C.GEOMETRY], ff.engine_ids[C.MESH]) == ("persistcad", "polymesher")
    assert not op.is_dx and not ff.is_dx
    # OpenFOAM şablonları etkilenmedi (paylaşılan DEFAULT_ENGINE_IDS ezilmedi)
    for tid in ("fluid_flow", "oscar"):
        t = R.TEMPLATES[tid]
        assert all(not R.is_private_engine(t.engine_ids[c]) for c in t.cells)
    assert R.DEFAULT_ENGINE_IDS[C.SETUP] == "oscar_setup" and R.DEFAULT_ENGINE_IDS[C.SOLUTION] == "oscar_solution"


def test_no_new_cell_type_and_is_private_engine():
    # yeni hücre tipi YOK: Private motorlar var olan Kurulum/Çözüm/Sonuçlar tiplerini kullanır
    assert not [m for m in C if "private" in m.value.lower() or "private" in m.name.lower()]
    assert set(R.OSCAR_PRIVATE_ENGINE_IDS) == {C.SETUP, C.SOLUTION, C.RESULTS}
    assert set(R.OSCAR_PRIVATE_ENGINE_IDS.values()) == {"oscar_private_setup", "oscar_private_solution",
                                                        "oscar_private_results"}
    for eid in R.OSCAR_PRIVATE_ENGINE_IDS.values():
        assert R.is_private_engine(eid)
    for eid in ("oscar_setup", "oscar_solution", "oscar_results", "persistcad", "polymesher", "", None, "setup_oscar_private"):
        assert not R.is_private_engine(eid), eid
    # her şablonun her hücre tipi bir motora eşlenmiş; Private şablonlar yalnız Private id'leri taşır (geometri/ağ hariç)
    for tid in ("oscar_private", "fluid_flow_private"):
        for ct, eid in R.TEMPLATES[tid].engine_ids.items():
            assert R.is_private_engine(eid) == (ct in R.OSCAR_PRIVATE_ENGINE_IDS), (tid, ct, eid)


def test_toolbox_contains_private_templates_in_right_groups():
    groups = dict(R.TOOLBOX)
    assert groups[R.GROUP_ANALYSIS] == ["fluid_flow", "fluid_flow_corrected", "fluid_flow_private"]
    assert "oscar_private" in groups[R.GROUP_COMPONENT]
    flat = [t for _, ts in R.TOOLBOX for t in ts]
    assert len(flat) == len(set(flat)) and set(flat) == set(R.TEMPLATES)      # her şablon araç kutusunda, tekrarsız
    assert [t.id for t in R.toolbox_templates()] == flat
    assert flat.index("oscar") < flat.index("oscar_private") < flat.index("results")


@pytest.mark.parametrize("fake", [True, False])
def test_default_registry_has_private_engines_and_aliases(fake):
    reg = default_registry(fake=fake)
    for eid, alias, ct in (("oscar_private_setup", "setup_oscar_private", C.SETUP),
                           ("oscar_private_solution", "solution_oscar_private", C.SOLUTION),
                           ("oscar_private_results", "results_oscar_private", C.RESULTS)):
        e = reg.get(eid)
        assert e.engine_id == eid and e.cell_type == ct and reg.get(alias) is e
    if not fake:
        assert isinstance(reg.get("oscar_private_setup"), OscarPrivateSetupEngine)
        assert isinstance(reg.get("oscar_private_solution"), OscarPrivateSolutionEngine)
        assert isinstance(reg.get("oscar_private_results"), OscarPrivateResultsEngine)
    # OpenFOAM motorları ayrı nesneler
    assert reg.get("oscar_setup") is not reg.get("oscar_private_setup")


# =============================================================================================== 2) settings / bundled
def test_settings_bundled_dir_and_resolution(tmp_path):
    assert S.BUNDLED["oscar_private_dir"] == "oscar_private"
    assert S.bundled_dir("oscar_private_dir") == S.app_root() / "bilesenler" / "oscar_private"
    st = S.WorkbenchSettings()
    assert Path(st.oscar_private_dir) == REPO / "bilesenler" / "oscar_private"          # gömülü klasör mevcut
    assert "oscar_private_dir" in st.to_dict()
    # boş / geçerli özel yol / taşınmış (yok) gömülü yol
    assert S.resolve_tool_dir("oscar_private_dir", "") == str(REPO / "bilesenler" / "oscar_private")
    custom = tmp_path / "benim_oscar_private"
    custom.mkdir()
    assert S.resolve_tool_dir("oscar_private_dir", str(custom)) == str(custom)
    moved = "X:/eski/bilesenler/oscar_private"
    assert S.resolve_tool_dir("oscar_private_dir", moved) == str(REPO / "bilesenler" / "oscar_private")
    # from_dict/migrate: boş değer gömülüye çevrilir, özel yol korunur; eski json'da alan yoksa varsayılan gelir
    assert S.WorkbenchSettings.from_dict({"oscar_private_dir": ""}).oscar_private_dir == str(REPO / "bilesenler" / "oscar_private")
    assert S.WorkbenchSettings.from_dict({"oscar_private_dir": str(custom)}).oscar_private_dir == str(custom)
    assert S.WorkbenchSettings.from_dict({"nprocs": 2}).oscar_private_dir == st.oscar_private_dir
    # kaydet/yükle gidiş-dönüş
    p = tmp_path / "s.json"
    S.WorkbenchSettings(oscar_private_dir=str(custom)).save(p)
    assert S.WorkbenchSettings.load(p).oscar_private_dir == str(custom)
    # motor tarafı tool_setting aynı alanı okur
    assert opc.solver_dir(S.WorkbenchSettings(oscar_private_dir=str(custom))) == custom


# =============================================================================================== 3) eşitleme muafiyeti
def test_components_sync_never_touches_oscar_private(tmp_path, monkeypatch):
    assert cs.NEVER_SYNCED == ("oscar_private",)
    monkeypatch.delenv("MTAGWB_SYNC_EXTERNAL", raising=False)
    # dış eşitleme KAPALI ve AÇIK iken de dev_dirs'te oscar_private yoktur
    for ex in ({}, {"sync_external": True}):
        assert not (set(cs.NEVER_SYNCED) & set(cs.dev_dirs(settings(extra=ex))))
    # bilesenler/ kökünü tmp'ye yönlendir; tüm geliştirme klasörlerini içinde oscar_private bulunan dizinlere ver
    bil = tmp_path / "bilesenler"
    (bil / "oscar_private" / "bin").mkdir(parents=True)
    sentinel = bil / "oscar_private" / "bin" / "oscar_private"
    sentinel.write_text("benim ikilim")
    os.utime(sentinel, (1_000_000, 1_000_000))
    before = sorted(p.relative_to(bil).as_posix() for p in bil.rglob("*"))
    monkeypatch.setattr(cs, "bundled", lambda name: bil / name)
    dev = {}
    for key in ("persistcad_dev_dir", "mesher_dev_dir", "solver_dev_dir", "swirler_dev_dir"):
        d = tmp_path / key
        (d / "oscar_private" / "bin").mkdir(parents=True)
        (d / "oscar_private" / "bin" / "oscar_private").write_text("DIŞ KOPYA")
        (d / "yeni_dosya.txt").write_text("x")
        dev[key] = str(d)
    rep = cs.sync_components(settings(extra={"sync_external": True, **dev}), lambda lvl, t: None, build=False)
    assert rep.ok, rep.errors
    assert sentinel.read_text() == "benim ikilim" and int(sentinel.stat().st_mtime) == 1_000_000
    after = sorted(p.relative_to(bil).as_posix() for p in bil.rglob("*"))
    # Eşitleme diğer bileşenlere yazar (kanıt: eşitleme çalıştı) ama oscar_private altında yeni dosya doğmaz
    assert rep.copied and [x for x in after if x not in before]
    assert not [x for x in after if x.startswith("oscar_private") and x not in before]
    # bilesenleri_guncelle.bat de bu bileşene dokunmaz
    bat = (REPO / "bilesenler" / "bilesenleri_guncelle.bat").read_text(encoding="utf-8", errors="replace").lower()
    assert "oscar_private" not in bat


# =============================================================================================== 4) accepts kuralları
def _c(t, eid, outputs=None, uid="X1"):
    return make_cell(uid, t, eid, outputs=outputs)


PRIV = {"setup": _c(C.SETUP, "oscar_private_setup"), "sol": _c(C.SOLUTION, "oscar_private_solution"),
        "res": _c(C.RESULTS, "oscar_private_results")}
FOAM = {"setup": _c(C.SETUP, "oscar_setup"), "sol": _c(C.SOLUTION, "oscar_solution"), "res": _c(C.RESULTS, "oscar_results")}


@pytest.mark.parametrize("fake", [True, False])
def test_accepts_private_engines_reject_openfoam_cells(fake):
    reg = default_registry(fake=fake)
    mesh = _c(C.MESH, "polymesher", {"foam_case": "/x"})
    geom = _c(C.GEOMETRY, "persistcad")
    ext_ok = _c(C.EXTERNAL_DATA, "external_data", {"foam_case": "/x"})
    ext_empty = _c(C.EXTERNAL_DATA, "external_data")
    ext_step = _c(C.EXTERNAL_DATA, "external_data", {"step": "/x.step"})
    s, so, r = (reg.get(f"oscar_private_{k}") for k in ("setup", "solution", "results"))
    # Kurulum
    assert s.accepts(mesh) and s.accepts(ext_ok) and s.accepts(ext_empty) and s.accepts(PRIV["setup"])
    assert not s.accepts(FOAM["setup"]) and not s.accepts(ext_step) and not s.accepts(geom) and not s.accepts(PRIV["sol"])
    # Çözüm
    assert so.accepts(PRIV["setup"])
    assert not so.accepts(FOAM["setup"]) and not so.accepts(mesh) and not so.accepts(PRIV["sol"])
    # Sonuçlar
    assert r.accepts(PRIV["sol"]) and r.accepts(PRIV["res"])
    assert not r.accepts(FOAM["sol"]) and not r.accepts(FOAM["res"]) and not r.accepts(PRIV["setup"])


@pytest.mark.parametrize("fake", [True, False])
def test_accepts_openfoam_engines_reject_private_cells(fake):
    reg = default_registry(fake=fake)
    mesh = _c(C.MESH, "polymesher", {"foam_case": "/x"})
    s, so, r = reg.get("oscar_setup"), reg.get("oscar_solution"), reg.get("oscar_results")
    assert s.accepts(mesh) and s.accepts(FOAM["setup"])
    assert not s.accepts(PRIV["setup"])
    assert so.accepts(FOAM["setup"]) and not so.accepts(PRIV["setup"])
    assert r.accepts(FOAM["sol"]) and r.accepts(FOAM["res"])
    assert not r.accepts(PRIV["sol"]) and not r.accepts(PRIV["res"])


def _project(tmp_path, fake=True):
    p = Project()
    p.save(tmp_path / "t.wbpj")
    p.engines = default_registry(fake=fake)
    return p


@pytest.mark.parametrize("fake", [True, False])
def test_project_connections_do_not_mix_engines(tmp_path, fake):
    p = _project(tmp_path, fake)
    a = p.add_system("fluid_flow")                  # OpenFOAM: A1..A5
    b = p.add_system("oscar_private")               # B1 Setup, B2 Çözüm, B3 Sonuç (Private)
    c = p.add_system("oscar")                       # C1..C3 (OpenFOAM)
    d = p.add_system("oscar_private")               # D1..D3 (Private)
    assert [p.cells[u].engine_id for u in b.cells] == ["oscar_private_setup", "oscar_private_solution", "oscar_private_results"]
    mesh = a.cells[1]
    # ağ -> her iki Kurulum'a gider
    assert p.can_connect(mesh, b.cells[0])[0] and p.can_connect(mesh, c.cells[0])[0]
    # Kurulum -> Kurulum: yalnız aynı motor ailesi
    assert p.can_connect(b.cells[0], d.cells[0])[0]
    assert not p.can_connect(c.cells[0], b.cells[0])[0] and not p.can_connect(b.cells[0], c.cells[0])[0]
    # Sonuçlar -> Sonuçlar (çoklu girişli): yalnız aynı aile
    assert p.can_connect(b.cells[2], d.cells[2])[0]
    assert not p.can_connect(c.cells[2], b.cells[2])[0] and not p.can_connect(b.cells[2], c.cells[2])[0]
    why = p.can_connect(c.cells[2], b.cells[2])[1]
    assert "kabul etmiyor" in why
    # yeni sisteme veri aktarımı: karışma ValueError
    with pytest.raises(ValueError):
        p.add_system("oscar_private", transfer_from=c.cells[0])
    with pytest.raises(ValueError):
        p.add_system("oscar", transfer_from=b.cells[0])
    ok = p.add_system("oscar_private", transfer_from=mesh)         # ağ iki aileye de aktarılabilir
    assert p.cells[ok.cells[0]].engine_id == "oscar_private_setup"
    # bırakma hedefleri (transfer): OpenFOAM hücreleri Private şablonun transfer hedefi değildir
    tr = set(p.valid_drop_targets("oscar_private")["transfer"])
    assert mesh in tr and b.cells[0] in tr and d.cells[2] in tr
    assert not tr & set(c.cells)


# =============================================================================================== 5) share bağı motor ailesi (OSCAR ↔ OSCAR Private) — core/project.py düzeltmesi
def test_share_link_must_respect_engine_family(tmp_path):
    p = _project(tmp_path)
    foam = p.add_system("oscar")                    # C1: OpenFOAM Kurulum
    priv = p.add_system("oscar_private")            # B1: Private Kurulum
    # beklenen: farklı motor ailesi arasında paylaşım reddedilir
    assert not p.can_connect(foam.cells[0], priv.cells[0], "share")[0]
    assert not p.can_connect(priv.cells[0], foam.cells[0], "share")[0]
    with pytest.raises(ValueError):
        p.add_system("oscar_private", share_from=foam.cells[0])
    assert foam.cells[0] not in p.valid_drop_targets("oscar_private")["share"]


def test_share_between_same_family_works(tmp_path):
    """Açığın karşıt yüzü: aynı aile paylaşımı çalışmalı (düzeltme bunu bozmamalı)."""
    p = _project(tmp_path)
    a = p.add_system("oscar_private")
    b = p.add_system("oscar_private")
    assert p.can_connect(a.cells[0], b.cells[0], "share")[0]
    s = p.add_system("fluid_flow_private", share_from=a.cells[0])
    assert s.cells[0] == a.cells[0]                                # paylaşılan Kurulum
    assert [p.cells[u].engine_id for u in s.cells] == ["oscar_private_setup", "oscar_private_solution", "oscar_private_results"]


def test_share_hole_is_caught_at_runtime_by_solution_guard(tmp_path):
    """Açık kapanana dek: Çözüm hücresi OpenFOAM Kurulum girişini çalışma/validate anında reddetmeli."""
    exe = stub_exe(tmp_path)
    foam_setup = make_cell("C1", C.SETUP, "oscar_setup",
                           outputs={"case_dir": str(tmp_path / "ofoam"), "solver": "simpleFoam"})
    (tmp_path / "ofoam").mkdir()
    (tmp_path / "ofoam" / "case.json").write_text("{}")
    eng, ctx, res = run_solution(tmp_path, foam_setup, exe)
    assert not res.ok and "OpenFOAM Kurulum hücresi OSCAR Private çözücüsüne bağlanamaz" in res.message
    assert any("OpenFOAM Kurulum" in m for m in eng.validate(ctx))
    assert not stub_calls(exe)                         # çözücü hiç başlatılmadı


def test_results_guard_rejects_openfoam_solution_input(tmp_path):
    """İP-5d: Private Sonuçlar, share bağıyla gelen OpenFOAM Çözüm girişini reddeder (xfail kaldırıldı)."""
    sol = make_cell("C2", C.SOLUTION, "oscar_solution", outputs={"case_dir": str(tmp_path), "metrics": {"pressure_drop": 3.0}})
    cell = make_cell("C3", C.RESULTS, "oscar_private_results")
    ctx = make_ctx(cell, tmp_path / "res", inputs=[sol], tool_settings=tsettings())
    res = OscarPrivateResultsEngine().update(ctx)
    assert not res.ok


# =============================================================================================== 6) ikili yolu
def test_solver_exe_priority_and_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("MTAGWB_OSCAR_PRIVATE_EXE", raising=False)
    d = tmp_path / "op"
    (d / "bin").mkdir(parents=True)
    binf = d / "bin" / "oscar_private"
    binf.write_text("x")
    st = settings(oscar_private_dir=str(d), extra={})
    assert opc.solver_exe(st) == str(binf)                                   # <dir>/bin/oscar_private
    flat = tmp_path / "op2"
    flat.mkdir()
    (flat / "oscar_private").write_text("x")
    assert opc.solver_exe(settings(oscar_private_dir=str(flat), extra={})) == str(flat / "oscar_private")   # <dir>/oscar_private
    monkeypatch.setenv("MTAGWB_OSCAR_PRIVATE_EXE", str(tmp_path / "env_exe"))
    assert opc.solver_exe(st) == str(tmp_path / "env_exe")                   # ortam > dizin
    st2 = settings(oscar_private_dir=str(d), extra={"oscar_private_exe": str(tmp_path / "extra_exe")})
    assert opc.solver_exe(st2) == str(tmp_path / "extra_exe")                # extra > ortam
    assert opc.solver_exe({"extra": {"oscar_private_exe": "/a/b"}}) == "/a/b"       # sözlük ayarlar
    monkeypatch.delenv("MTAGWB_OSCAR_PRIVATE_EXE")
    nothing = settings(oscar_private_dir=str(tmp_path / "yok"), extra={})
    missing = opc.solver_exe(nothing)
    assert "oscar_private" in missing and not os.path.exists(missing)       # beklenen yol döner
    msgs = OscarPrivateSetupEngine().validate(make_ctx(make_cell("A3", C.SETUP, "oscar_private_setup"), tmp_path / "w",
                                                       inputs=[mesh_cell(tmp_path)], tool_settings=nothing))
    assert any("OSCAR Private çözücüsü bulunamadı" in m and missing in m for m in msgs)
    msgs = OscarPrivateSolutionEngine().validate(make_ctx(make_cell("A4", C.SOLUTION, "oscar_private_solution"),
                                                          tmp_path / "w2", tool_settings=nothing))
    assert any("bulunamadı" in m for m in msgs)


# =============================================================================================== 7) Kurulum: tip çıkarımı
def test_setup_type_inference_from_names_hints_and_foam_types(tmp_path):
    exe = stub_exe(tmp_path)
    _eng, _ctx, res = run_setup(tmp_path, mesh_cell(tmp_path), exe, case=default_bc(2.0))
    assert res.ok, res.message
    case = written_case(res)
    b = case["boundaries"]
    assert b["inlet"]["type"] == "velocity-inlet" and b["inlet"]["velocity_magnitude"] == 2.0
    assert b["outlet"]["type"] == "pressure-outlet"
    assert b["walls"]["type"] == "wall" and b["frontBack"]["type"] == "empty"          # foam 'empty' -> empty
    assert case["schema"] == opc.CASE_SCHEMA and case["mesh"] == {"type": "polyMesh", "path": "constant/polyMesh", "scale": 1.0}
    assert case["output"]["dir"] == "results" and case["output"]["vtu"] is True and case["output"]["foam"]["enabled"] is True
    # İP-F4: Kurulum FoamStudio vakası yazar (OSCAR ile aynı dosyalar) + case.json; model hücre ayarına çevrildi (eski 'case')
    cd = Path(res.outputs["case_dir"])
    for f in ("foamstudio.json", "0/U", "0/p", "system/controlDict", "case.json"):
        assert (cd / f).is_file(), f
    assert res.outputs["model"] == str(cd / "foamstudio.json")
    assert res.outputs["solver"] == "oscar_private" and res.outputs["cells"] == 4
    assert {x["name"]: x["zone"] for x in res.outputs["boundaries"]} == {"inlet": "inlet", "outlet": "outlet", "walls": "wall",
                                                                          "frontBack": "empty"}
    # ağ (polyMesh) vaka dizinine KOPYALANDI (başvuru değil)
    assert (Path(res.outputs["case_dir"]) / "constant" / "polyMesh" / "boundary").is_file()
    # çözücüye --check ile çağrıldı
    assert any("--check" in c["argv"] for c in stub_calls(exe))


@pytest.mark.parametrize("name,foam,hint,expect", [
    ("inlet", "patch", "", "inlet"), ("Giris_1", "patch", "", "inlet"), ("in", "patch", "", "inlet"),
    ("outlet", "patch", "", "outlet"), ("cikis", "patch", "", "outlet"), ("p_out", "patch", "", "outlet"),
    ("hub", "patch", "", "wall"), ("liner_wall", "patch", "", "wall"), ("sym1", "patch", "", "symmetry"),
    ("xyz", "patch", "", None), ("a", "empty", "", "empty"), ("inlet", "symmetryPlane", "", "symmetry"),
    ("inlet", "patch", "outlet", "outlet"),         # mesher ipucu addan önce gelir
    ("xyz", "patch", "velocity-inlet", "inlet"), ("inlet", "wall", "", "wall"),   # foam wall ad'dan önce gelir
    ("xyz", "patch", "pressure-outlet", "outlet"),
])
def test_guess_zone_priority(name, foam, hint, expect):
    assert opc.guess_zone(name, hint, foam) == expect


def test_setup_priority_defaults_base_settings_hint_params(tmp_path):
    patches = [{"name": "inlet", "type": "", "foam_type": "patch"}, {"name": "outlet", "type": "", "foam_type": "patch"},
               {"name": "walls", "type": "", "foam_type": "wall"}]
    base = {"fluid": {"rho": 2.0, "mu": 0.5}, "control": {"iterations": 111}, "mesh": {"scale": 99},
            "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 7.0}}, "output": {"dir": "zzz"}}
    # varsayılan < base
    case, miss, _s = opc.build_case(None, None, patches, base=base)
    assert case["fluid"]["rho"] == 2.0 and case["fluid"]["cp"] == 1006.43 and case["control"]["iterations"] == 111
    assert case["mesh"]["scale"] == 1.0 and case["output"]["dir"] == "results"      # base mesh/output yok sayılır
    assert case["boundaries"]["inlet"]["velocity_magnitude"] == 7.0 and not miss
    # base < hücre ayarı
    sc = {"fluid": {"rho": 3.0}, "control": {"iterations": 222}, "boundaries": {"inlet": {"velocity_magnitude": 8.0}}}
    case, miss, _s = opc.build_case(sc, None, patches, base=base)
    assert case["fluid"]["rho"] == 3.0 and case["fluid"]["mu"] == 0.5 and case["control"]["iterations"] == 222
    assert case["boundaries"]["inlet"]["velocity_magnitude"] == 8.0
    # hücre ayarı < params
    case, _m, _s = opc.build_case(sc, {"fluid.rho": 4.0, "iterations": 7, "boundaries.inlet.velocity": 9.0}, patches, base=base)
    assert case["fluid"]["rho"] == 4.0 and case["control"]["iterations"] == 7
    assert case["boundaries"]["inlet"]["velocity_magnitude"] == 9.0
    # açık ayar tipi, ad/ipucu çıkarımının ÜSTÜNDE
    sc2 = {"boundaries": {"inlet": {"type": "mass-flow-inlet", "mass_flow": 0.3}, "outlet": {"type": "wall"}}}
    case, miss, summ = opc.build_case(sc2, None, patches)
    assert case["boundaries"]["inlet"]["type"] == "mass-flow-inlet" and case["boundaries"]["outlet"]["type"] == "wall"
    assert not miss and {s["name"]: s["zone"] for s in summ}["inlet"] == "inlet"
    # ipucu (mesher) addan üstün: 'inlet' adlı ama ipucu 'outlet'
    hp = [{"name": "inlet", "type": "outlet", "foam_type": "patch"}]
    case, _m, _s = opc.build_case(None, None, hp)
    assert case["boundaries"]["inlet"]["type"] == "pressure-outlet"
    # vakada olup ağda olmayan sınır atlanır (log'lanır)
    logs = []
    case, _m, _s = opc.build_case({"boundaries": {"hayalet": {"type": "wall"}}}, None, patches[:1], log=logs.append)
    assert "hayalet" not in case["boundaries"] and any("hayalet" in x for x in logs)


def test_setup_from_upstream_setup_inherits_base_case(tmp_path):
    """Kurulum -> Kurulum zinciri: üst vaka taban olur (akışkan/sayısal ayarlar), sınır bölgeleri ipucu."""
    exe = stub_exe(tmp_path)
    up = setup_cell_with_case(tmp_path, {**BASE_CASE, "fluid": {"rho": 5.0, "mu": 0.02}, "control": {"iterations": 77}})
    up.outputs["boundaries"] = [{"name": "inlet", "zone": "inlet", "type": "velocity-inlet"},
                                {"name": "outlet", "zone": "outlet", "type": "pressure-outlet"},
                                {"name": "walls", "zone": "wall", "type": "wall"},
                                {"name": "frontBack", "zone": "empty", "type": "empty"}]
    eng, ctx, res = run_setup(tmp_path, None, exe, case=default_bc(0.4), inputs=[up])
    assert res.ok, res.message
    case = written_case(res)
    assert case["fluid"]["rho"] == 5.0 and case["control"]["iterations"] == 77
    assert case["boundaries"]["inlet"]["velocity_magnitude"] == 0.4
    assert eng.accepts(up) and (Path(res.outputs["case_dir"]) / "constant/polyMesh/boundary").is_file()


# =============================================================================================== 8) Kurulum: eksik sınır koşulu
def test_setup_missing_boundary_condition_errors(tmp_path):
    """İP-F4: sınır koşulları FoamStudio kurallarıyla tamamlanır (tanımsız yama -> ad/ağ tipinden tahmin, değer -> FoamStudio
    varsayılanı); OSCAR Private'ın desteklemediği seçenekler FoamStudio alan yoluyla EngineError."""
    exe = stub_exe(tmp_path)
    # (a) tipi belirlenemeyen yama: FoamStudio gibi duvar
    m = mesh_cell(tmp_path, PATCHES + [("xyz", "patch", 4)], name="m_a")
    eng, ctx, res = run_setup(tmp_path, m, exe, case=default_bc(), wd="s_a")
    assert res.ok, res.message
    assert written_case(res)["boundaries"]["xyz"]["type"] == "wall"
    # (b) giriş hızı tanımsız (eski ayar): FoamStudio varsayılanı + çeviri notu
    _e, ctx_b, res_b = run_setup(tmp_path, mesh_cell(tmp_path, name="m_b"), exe, case={}, wd="s_b")
    assert res_b.ok and written_case(res_b)["boundaries"]["inlet"]["velocity_magnitude"] == 1.0
    assert any("giriş hızı tanımsızdı" in x for x in ctx_b.lines)
    # (c) desteklenmeyen yama tipi -> hata (FoamStudio alan yolu ile)
    m_d = mesh_cell(tmp_path, PATCHES + [("per1", "cyclic", 4)], name="m_d")
    _e, c3, res_d = run_setup(tmp_path, m_d, exe, case=default_bc(), wd="s_d")
    assert not res_d.ok and "desteklemiyor" in res_d.message and "per1" in res_d.message
    assert not (Path(c3.workdir) / "case" / "case.json").exists()          # yarım vaka (case.json) bırakılmadı
    # (d) desteklenmeyen FoamStudio modeli: Spalart-Allmaras, zamana bağlı -> hepsi tek iletide, alan yollarıyla
    cell = make_cell("A3", C.SETUP, "oscar_private_setup",
                     settings={"model": {"general": {"time": "transient"},
                                         "models": {"viscous": {"model": "spalart-allmaras"}}}})
    ctx_e = make_ctx(cell, tmp_path / "s_e", inputs=[mesh_cell(tmp_path, name="m_e")], tool_settings=tsettings(exe))
    res_e = OscarPrivateSetupEngine().update(ctx_e)
    assert not res_e.ok and "general.time" in res_e.message and "models.viscous.model" in res_e.message
    # (e) parametre ile değer verilir
    _e, _c5, res_f = run_setup(tmp_path, mesh_cell(tmp_path, name="m_f"), exe, case={}, wd="s_f",
                               params={"boundaries.inlet.velocity": 1.5})
    assert res_f.ok and written_case(res_f)["boundaries"]["inlet"]["velocity_magnitude"] == 1.5


def test_setup_error_paths_no_mesh_no_exe_and_check_failure(tmp_path):
    exe = stub_exe(tmp_path)
    _e, _c, res = run_setup(tmp_path, None, exe, inputs=[])
    assert not res.ok and "Üst hücrede ağ yok" in res.message
    _e, _c, res = run_setup(tmp_path, mesh_cell(tmp_path), tmp_path / "yok" / "oscar_private", case=default_bc(), wd="s2")
    assert not res.ok and "OSCAR Private çözücüsü bulunamadı" in res.message
    # --check başarısız -> "Vaka denetimi başarısız: <HATA satırı>"
    exe_bad = stub_exe(tmp_path / "bad", check_rc=1, check_out="HATA: sınır 'inlet': hız yönü yok")
    _e, _c, res = run_setup(tmp_path, mesh_cell(tmp_path, name="mm"), exe_bad, case=default_bc(), wd="s3")
    assert not res.ok and res.message == "Vaka denetimi başarısız: sınır 'inlet': hız yönü yok"
    # eski ikili --check bilmiyor (çıkış 2 + 'bilinmeyen bayrak') -> atlanır, vaka yine yazılır
    exe_old = stub_exe(tmp_path / "old", check_rc=2, check_out="HATA: bilinmeyen bayrak '--check'")
    _e, ctx, res = run_setup(tmp_path, mesh_cell(tmp_path, name="m4"), exe_old, case=default_bc(), wd="s4")
    assert res.ok and any("--check bayrağını bilmiyor" in x for x in ctx.lines)


# =============================================================================================== 9) Kurulum: parametre uygulama
def test_setup_parameters_listed_and_applied_roundtrip(tmp_path):
    """İP-F4: parametreler OSCAR Kurulum ile aynı (FoamStudio model yolları); eski Private anahtarları da uygulanır."""
    exe = stub_exe(tmp_path)
    patches = [("inlet", "patch", 4), ("outlet", "patch", 4), ("hot", "wall", 4), ("flux", "wall", 4), ("sym1", "patch", 4)]
    case = {"boundaries": {"inlet": {"velocity_magnitude": 2.0, "temperature": 310.0},
                           "hot": {"thermal": "temperature", "wall_temperature": 400.0},
                           "flux": {"thermal": "heat-flux", "heat_flux": 50.0}}, "physics": {"energy": True}}
    m = mesh_cell(tmp_path, patches)
    eng, ctx, res = run_setup(tmp_path, m, exe, case=case)
    assert res.ok, res.message
    recs = {r["key"]: r for r in eng.available_parameters(ctx)}
    for k in ("boundaries.inlet.velocity", "boundaries.inlet.temperature", "boundaries.outlet.pressure",
              "boundaries.hot.wall_temperature", "run.iterations"):
        assert k in recs, k
        assert recs[k]["direction"] == "input"
    assert recs["boundaries.inlet.velocity"]["value"] == 2.0 and recs["boundaries.hot.wall_temperature"]["value"] == 400.0
    assert recs["run.iterations"]["value"] == 200                       # FoamStudio varsayılanı
    # Her kayıt anahtarı verilen değeri vakada gerçekten değiştirmeli (anahtar ↔ uygulama sözleşmesi)
    where = {"velocity": "velocity_magnitude", "temperature": "temperature", "pressure": "pressure",
             "wall_temperature": "wall_temperature"}          # turb_intensity: laminer vakada çözücüye gitmez
    params = {k: (r["value"] or 0.0) + 11.0 for k, r in recs.items()}
    params.update({"fluid.rho": 2.5, "boundaries.flux.heat_flux": 77.0})            # eski Private anahtarları
    cell2 = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": case})
    ctx2 = make_ctx(cell2, tmp_path / "setup2", inputs=[m], params=params, tool_settings=tsettings(exe))
    res2 = OscarPrivateSetupEngine().update(ctx2)
    assert res2.ok, res2.message
    out = written_case(res2)
    for k, v in params.items():
        if k.startswith("boundaries.") and k.split(".")[2] in where:
            _b, n, fld = k.split(".")
            assert out["boundaries"][n][where[fld]] == pytest.approx(v), k
    assert out["control"]["iterations"] == 211 and res2.outputs["metrics"]["iterations_set"] == 211.0
    assert out["fluid"]["rho"] == 2.5 and out["boundaries"]["flux"]["heat_flux"] == 77.0
    # çevrilmiş model hücre ayarında (bir kerelik); parametre değerleri ayara yazılmaz
    assert ctx2.cell.settings["model"]["boundaries"][0]["vel_mag"] == 2.0


def test_setup_param_edge_cases_warn_and_do_not_corrupt(tmp_path):
    patches = [{"name": "inlet", "type": "", "foam_type": "patch"}, {"name": "outlet", "type": "", "foam_type": "patch"},
               {"name": "w", "type": "", "foam_type": "wall"}]
    logs = []
    case, miss, _s = opc.build_case(default_bc(1.0), {
        "boundaries.outlet.velocity": 5.0,            # çıkışa hız: yoksayılmalı
        "boundaries.nope.pressure": 1.0,              # olmayan sınır
        "boundaries.inlet.bilinmeyen": 3.0,           # tanınmayan alan
        "foo.bar": 1.0, "fluid.rho": "abc",           # tanınmayan anahtar, sayısal olmayan değer
        "boundaries.w.wall_temperature": 350.0,       # duvar: thermal otomatik 'temperature'
        "physics.energy": "true", "physics.turbulence": "k-omega-sst", "iterations": "12.6"},
        patches, log=logs.append)
    assert not miss
    assert "velocity_magnitude" not in case["boundaries"]["outlet"]
    assert case["boundaries"]["inlet"]["velocity_magnitude"] == 1.0
    assert case["fluid"]["rho"] == 1.225                                       # 'abc' uygulanmadı
    assert case["boundaries"]["w"]["thermal"] == "temperature" and case["boundaries"]["w"]["wall_temperature"] == 350.0
    assert case["physics"]["energy"] is True and case["physics"]["turbulence"] == "k-omega-sst"
    assert case["control"]["iterations"] == 13
    joined = "\n".join(logs)
    for frag in ("hız girişi değil", "'nope' yok", "tanınmadı", "foo.bar"):
        assert frag in joined, frag


# =============================================================================================== 10) Çözüm: seyreltme / özet
def test_solution_log_thinning_and_summary_metrics(tmp_path):
    exe = stub_exe(tmp_path, converge_at=35)
    up = setup_cell_with_case(tmp_path, {**BASE_CASE, "control": {"iterations": 100}})
    lines: list[str] = []
    eng, ctx, res = run_solution(tmp_path, up, exe, st={"log_every": 10}, log=lines.append)
    assert res.ok, res.message
    iters = [x for x in lines if x.startswith("Iter")]
    nums = [opc.parse_iter_line(x)[0] for x in iters]
    assert nums == [1, 10, 20, 30, 35]                       # ilk, her 10., ve YAKINSADI öncesi son satır
    assert len(iters) < 35
    i35 = next(i for i, x in enumerate(lines) if x.startswith("Iter") and opc.parse_iter_line(x)[0] == 35)
    iy = next(i for i, x in enumerate(lines) if x.startswith("YAKINSADI"))
    assert i35 < iy                                          # bekleyen satır özel satırdan ÖNCE yazılır (sıra korunur)
    assert any(x.startswith("Bitti:") for x in lines) and any(x.startswith("Sonuçlar:") for x in lines)
    # özet -> çıktılar / out_params
    op = res.out_params
    assert op["iterations_done"] == 35.0 and op["converged"] == 1.0
    assert op["inlet_mass_flow"] == 0.5 and op["pressure_drop"] == 12.5
    assert op["inlet.mass_flow"] == -0.5 and op["outlet.mass_flow"] == 0.5 and op["inlet.p_avg"] == 10.0
    assert op["walls.T_avg"] == 301.0 and op["walls.heat_rate"] == 2.5
    assert not any(k.startswith("frontBack.") for k in op)    # empty yama metriğe girmez
    assert op["res_Ux"] == 1e-7 and op["cells"] == 48.0 and res.outputs["metrics"] == op
    o = res.outputs
    assert o["status"] == "converged" and o["converged"] is True and o["latest_time"] == "35" and o["solver"] == "oscar_private"
    for k in ("result_vtu", "boundary_vtp", "residuals_csv", "summary", "log"):
        assert Path(o[k]).is_file(), k
    assert Path(o["log"]).name == "log.oscar_private" and Path(eng.log_path(ctx)) == Path(o["log"])
    assert "yakınsadı" in res.message and "35 iterasyon" in res.message
    assert not stop_leftovers(Path(o["case_dir"]))
    # Kurulum vakası değişmedi (Çözüm kopya üzerinde çalışır)
    assert json.loads((Path(up.outputs["case_dir"]) / "case.json").read_text())["control"]["iterations"] == 100


def test_solution_iterations_override_and_available_parameters(tmp_path):
    exe = stub_exe(tmp_path)
    up = setup_cell_with_case(tmp_path, BASE_CASE)                                   # vaka: 25
    seen = lambda: int((exe.parent / "iters_seen.txt").read_text())                    # noqa: E731
    run_solution(tmp_path, up, exe, wd="a")
    assert seen() == 25
    run_solution(tmp_path, up, exe, st={"iterations": 12}, wd="b")
    assert seen() == 12                                                                # ayar > vaka
    _e, _c, res = run_solution(tmp_path, up, exe, st={"iterations": 12}, params={"iterations": 7}, wd="c")
    assert seen() == 7 and res.out_params["iterations_done"] == 7.0                    # param > ayar
    assert res.outputs["status"] == "max_iterations" and "yakınsama ölçütü sağlanmadı" in res.message
    # hücre çıktısı oluştuktan sonra parametre kataloğu
    eng = OscarPrivateSolutionEngine()
    cell = make_cell("A4", C.SOLUTION, "oscar_private_solution", settings={"iterations": 9}, outputs=res.outputs)
    recs = {r["key"]: r for r in eng.available_parameters(make_ctx(cell, tmp_path / "d"))}
    assert recs["iterations"]["direction"] == "input" and recs["iterations"]["value"] == 9
    for k in ("iterations_done", "converged", "inlet_mass_flow", "pressure_drop", "inlet.mass_flow", "walls.heat_rate"):
        assert recs[k]["direction"] == "output", k
    assert recs["inlet.mass_flow"]["unit"] == "kg/s" and recs["walls.T_avg"]["unit"] == "K" and recs["res_p"]["value"] == 2e-6


def test_solution_stale_stop_file_does_not_stop_new_run(tmp_path):
    exe = stub_exe(tmp_path)
    up = setup_cell_with_case(tmp_path, BASE_CASE)
    cd = Path(up.outputs["case_dir"])
    (cd / opc.STOP_FILE).write_text("eski")
    (cd / "results").mkdir()
    (cd / "results" / opc.STOP_FILE).write_text("eski")
    _e, _c, res = run_solution(tmp_path, up, exe)
    assert res.ok and res.out_params["iterations_done"] == 25.0 and res.outputs["status"] == "max_iterations"
    assert not stop_leftovers(Path(res.outputs["case_dir"]))


def test_copy_case_and_stop_helpers(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    (src / "constant").mkdir(parents=True)
    (src / "results").mkdir()
    (src / "constant" / "a").write_text("1")
    (src / "case.json").write_text("{}")
    (src / opc.STOP_FILE).write_text("x")
    (src / "log.oscar_private").write_text("x")
    (src / "results" / "summary.json").write_text("{}")
    dst.mkdir()
    (dst / "eski_dosya").write_text("x")
    opc.copy_case(src, dst)
    assert sorted(p.relative_to(dst).as_posix() for p in dst.rglob("*")) == ["case.json", "constant", "constant/a"]
    opc.write_stop_file(dst)
    (dst / "results").mkdir()
    (dst / "results" / opc.STOP_FILE).write_text("x")
    assert len(stop_leftovers(dst)) == 2
    opc.remove_stop_files(dst)
    opc.remove_stop_files(dst)                                  # ikinci çağrı sessiz
    assert not stop_leftovers(dst)


# =============================================================================================== 11) Çözüm: hata yolu
def test_solution_error_paths(tmp_path):
    up = setup_cell_with_case(tmp_path, BASE_CASE)
    # summary status=error (çıkış kodu 1): ileti özetten
    exe = stub_exe(tmp_path / "e1", behavior="error_summary")
    _e, _c, res = run_solution(tmp_path, up, exe, wd="w1")
    assert not res.ok and res.message == "OSCAR Private hatası: ağ okunamadı: stub"
    # summary status=error ama çıkış kodu 0: yine hata
    exe = stub_exe(tmp_path / "e2", behavior="error_summary", rc_error=False)
    _e, _c, res = run_solution(tmp_path, up, exe, wd="w2")
    assert not res.ok and res.message == "OSCAR Private hatası: ağ okunamadı: stub"
    # summary yok, çıkış 1 + HATA satırı
    exe = stub_exe(tmp_path / "e3", behavior="error_rc1")
    _e, _c, res = run_solution(tmp_path, up, exe, wd="w3")
    assert not res.ok and res.message == "OSCAR Private hatası: çözüm ıraksadı (NaN/Inf)."
    # çıkış 0 ama summary.json yok
    exe = stub_exe(tmp_path / "e4", behavior="no_summary")
    _e, _c, res = run_solution(tmp_path, up, exe, wd="w4")
    assert not res.ok and "summary.json üretmedi" in res.message
    # ikili yok
    _e, ctx, res = run_solution(tmp_path, up, tmp_path / "yok" / "oscar_private", wd="w5")
    assert not res.ok and "OSCAR Private çözücüsü bulunamadı" in res.message
    # üstte vaka yok
    exe = stub_exe(tmp_path / "e6")
    empty_setup = make_cell("A3", C.SETUP, "oscar_private_setup", outputs={"case_dir": str(tmp_path / "bos")})
    _e, _c, res = run_solution(tmp_path, empty_setup, exe, wd="w6")
    assert not res.ok and "kurulmuş vaka yok" in res.message
    # hata sonrası durdurma dosyası kalmaz
    assert not stop_leftovers(tmp_path / "w3" / "case")


# =============================================================================================== 12) iptal (sahte yavaş çözücü)
def _cancel_run(tmp_path, exe, wait_lines=3):
    up = setup_cell_with_case(tmp_path, {**BASE_CASE, "control": {"iterations": 100000}})
    cancel = threading.Event()
    seen = threading.Event()
    n = [0]

    def log(line):
        if line.startswith("Iter"):
            n[0] += 1
            if n[0] >= wait_lines:
                seen.set()
    box = {}

    def go():
        box["r"] = run_solution(tmp_path, up, exe, cancel=cancel, log=log)
    t = threading.Thread(target=go)
    t.start()
    assert seen.wait(20), "çözücü başlamadı"
    t0 = time.monotonic()
    cancel.set()
    t.join(30)
    dt = time.monotonic() - t0
    assert not t.is_alive()
    print(f"[iptal süresi: {dt:.2f} s]")
    return box["r"][2], dt, tmp_path / "sol" / "case"


def test_solution_cancel_graceful_via_stop_file_under_5s(tmp_path):
    exe = stub_exe(tmp_path, sleep=0.02)
    res, dt, case_dir = _cancel_run(tmp_path, exe)
    assert not res.ok and res.message == "İptal edildi"
    assert dt <= 5.0, f"iptal {dt:.2f} s sürdü"
    assert dt < 2.5                                            # zarif durdurma süreci öldürmeden bitirmeli
    assert not stop_leftovers(case_dir)


def test_solution_cancel_kills_stubborn_solver_after_grace(tmp_path):
    exe = stub_exe(tmp_path, behavior="stubborn", sleep=0.05)  # durdurma dosyasını yok sayar
    res, dt, case_dir = _cancel_run(tmp_path, exe)
    assert not res.ok and res.message == "İptal edildi"
    assert opc.STOP_WAIT_S <= dt < opc.STOP_WAIT_S + 3.0, f"{dt:.2f} s"     # 5 s zarif bekleme + öldürme
    assert not stop_leftovers(case_dir)
    time.sleep(0.3)
    assert not _procs_with(str(exe.parent)), "çözücü süreci öldürülmedi"


def _procs_with(needle: str) -> list[str]:
    out = []
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            c = p.read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if needle in c and "pytest" not in c:
            out.append(c)
    return out


# =============================================================================================== 13) Sonuçlar
def _solution_cell(tmp_path, summary: dict | None, metrics=None, eid="oscar_private_solution"):
    out = {"case_dir": str(tmp_path / "c"), "metrics": metrics or {}}
    if summary is not None:
        f = tmp_path / "summary.json"
        f.write_text(json.dumps(summary))
        out["summary"] = str(f)
    out["log"] = str(tmp_path / "log")
    return make_cell("A4", C.SOLUTION, eid, outputs=out)


SUMMARY = {"status": "converged", "converged": True, "iterations": 42, "elapsed_s": 1.5, "residuals": {"p": 1e-5},
           "mesh": {"cells": 100}, "global": {"inlet_mass_flow": 0.2, "pressure_drop": 9.0, "p_inlet_avg": 9.0, "p_outlet_avg": 0},
           "patches": [{"name": "in 1", "type": "velocity-inlet", "mass_flow": -0.2, "p_avg": 9.0},
                       {"name": "e", "type": "empty", "mass_flow": 0}]}


def test_results_reads_summary_and_writes_report(tmp_path):
    sol = _solution_cell(tmp_path, SUMMARY, metrics={"stale": 1.0})
    eng = OscarPrivateResultsEngine()
    cell = make_cell("A5", C.RESULTS, "oscar_private_results", settings={"derived": []})
    ctx = make_ctx(cell, tmp_path / "res", inputs=[sol])
    res = eng.update(ctx)
    assert res.ok, res.message
    m = res.out_params
    assert m["iterations_done"] == 42.0 and m["pressure_drop"] == 9.0 and m["in_1.mass_flow"] == -0.2 and "stale" not in m
    assert not any(k.startswith("e.") for k in m)
    rows = Path(res.outputs["report_csv"]).read_text().splitlines()
    assert rows[0] == "key,value" and any(r.startswith("pressure_drop,") for r in rows)
    assert res.outputs["metrics"] == m and "iterations_done=42" in res.message
    # üst Çözüm summary'si okunamazsa hücre metriklerine düşer (UYARI)
    sol2 = _solution_cell(tmp_path / "x", None, metrics={"pressure_drop": 3.0})
    (tmp_path / "x").mkdir(exist_ok=True)
    ctx2 = make_ctx(cell, tmp_path / "res2", inputs=[sol2])
    r2 = eng.update(ctx2)
    assert r2.ok and r2.out_params == {"pressure_drop": 3.0}
    # üstte hiçbir şey yok
    r3 = eng.update(make_ctx(cell, tmp_path / "res3", inputs=[]))
    assert not r3.ok and "çözüm ya da karşılaştırılacak sonuç yok" in r3.message
    # birimler
    recs = {r["key"]: r for r in eng.available_parameters(make_ctx(make_cell("A5", C.RESULTS, "oscar_private_results",
                                                                             outputs=res.outputs), tmp_path / "r4"))}
    assert recs["inlet_mass_flow"]["unit"] == "kg/s" and recs["p_inlet"]["unit"] == "Pa" and recs["in_1.mass_flow"]["unit"] == "kg/s"
    assert recs["pressure_drop"]["direction"] == "output"


def test_results_comparison_table_between_two_results(tmp_path):
    eng = OscarPrivateResultsEngine()
    other = make_cell("B5", C.RESULTS, "oscar_private_results", outputs={"metrics": {"pressure_drop": 4.0, "extra": 1.0}})
    sol = _solution_cell(tmp_path, SUMMARY)
    ctx = make_ctx(make_cell("A5", C.RESULTS, "oscar_private_results"), tmp_path / "res", inputs=[sol, other])
    res = eng.update(ctx)
    assert res.ok
    rows = Path(res.outputs["comparison_csv"]).read_text().splitlines()
    assert rows[0].startswith("cell,") and len(rows) == 3 and any(r.startswith("B5,") for r in rows)


# =============================================================================================== 14) sahte modda FFP zinciri
def test_fake_mode_ffp_chain_updates_and_param_reflow(tmp_path):
    p = _project(tmp_path, fake=True)
    a = p.add_system("fluid_flow_private")
    assert a.dirname == "FFP"
    (tmp_path / "m.pcad").write_text("{}")
    p.set_cell_settings("A1", {"pcad": str(tmp_path / "m.pcad")})
    logs = []
    up = Updater(p, p.engines, log=lambda lvl, t: logs.append((lvl, t)), settings=S.WorkbenchSettings())
    assert up.update_system(a.id), logs
    assert [p.cells[u].state.value for u in a.cells] == ["uptodate"] * 5
    setup, sol, res = (p.cells[u] for u in a.cells[2:])
    assert setup.outputs["solver"] == "oscar_private" and Path(setup.outputs["case_file"]).name == "case.json"
    case = json.loads(Path(setup.outputs["case_file"]).read_text())
    assert case["schema"] == "oscar-private-case/1" and case["boundaries"]["inlet"]["type"] == "velocity-inlet"
    assert sol.outputs["solver"] == "oscar_private" and Path(sol.outputs["log"]).name == "log.oscar_private"
    assert Path(sol.outputs["log"]).is_file() and sol.outputs["status"] in ("converged", "max_iterations")
    assert res.outputs["metrics"]["pressure_drop"] > 0 and Path(res.outputs["report_csv"]).is_file()
    dp1 = res.outputs["metrics"]["pressure_drop"]
    # Kurulum parametresi (hız) açılır, değişince Kurulum/Çözüm/Sonuçlar yeniden güncellenir; sonuç hıza göre değişir
    v = p.expose_parameter("A3", "boundaries.inlet.velocity", "v", 2.0, "m/s")
    o = p.expose_parameter("A5", "pressure_drop", "dp", 0.0, "Pa", "output")
    p.set_parameter(v.id, 2.0)
    p.set_cell_settings("A3", {"touch": 1})                        # güncelleme gereksinimini zorla
    assert up.update_system(a.id), logs
    dp2 = p.cells["A5"].outputs["metrics"]["pressure_drop"]
    p.set_parameter(v.id, 8.0)
    assert [p.cells[u].state.value for u in a.cells[2:]] != ["uptodate"] * 3
    assert up.update_system(a.id), logs
    dp3 = p.cells["A5"].outputs["metrics"]["pressure_drop"]
    assert dp1 > 0 and dp2 > 0 and dp3 > dp2 * 4 and p.find_parameter(o.id).value == pytest.approx(dp3)
    assert all(R.is_private_engine(p.cells[u].engine_id) for u in a.cells[2:])
    assert not [t for lvl, t in logs if lvl == "error"]


# =============================================================================================== 15) GERÇEK ikili
@pytest.fixture(scope="session")
def real_exe(tmp_path_factory):
    cxx = shutil.which("g++") or shutil.which("c++")
    srcs = sorted(OP_SRC.glob("*.cpp"))
    if not cxx or not srcs:
        pytest.skip("g++ ya da OSCAR Private kaynakları yok")
    out = tmp_path_factory.mktemp("op_build") / "oscar_private"
    try:
        r = subprocess.run([cxx, "-std=c++17", "-O1", "-o", str(out), *map(str, srcs), "-pthread"],
                           capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"derleme yapılamadı: {exc}")
    if r.returncode != 0 or not out.is_file():
        pytest.skip("OSCAR Private derlenemedi:\n" + r.stderr[-600:])
    return out


@pytest.fixture
def op_env(real_exe, monkeypatch):
    monkeypatch.setenv("MTAGWB_OSCAR_PRIVATE_EXE", str(real_exe))
    return real_exe


def box_mesh(tmp: Path, real_exe: Path, n=(24, 8, 1), name="mesh") -> object:
    """Gerçek çözücüyle kutu ağını OpenFOAM polyMesh olarak yaz (--write-mesh) ve Ağ hücresi döndür."""
    wd = tmp / (name + "_gen")
    wd.mkdir(parents=True)
    case = {"schema": "oscar-private-case/1",
            "mesh": {"type": "box", "n": list(n), "min": [0, 0, 0], "max": [1.0, 0.1, 0.01],
                     "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls", "zmin": "frontBack",
                               "zmax": "frontBack"}, "types": {"walls": "wall", "frontBack": "empty"}},
            "control": {"iterations": 1}, "output": {"dir": str(wd / "out")}}
    (wd / "box.json").write_text(json.dumps(case))
    foam = tmp / name
    pm = foam / "constant" / "polyMesh"
    r = subprocess.run([str(real_exe), str(wd / "box.json"), "--write-mesh", str(pm)], cwd=wd, capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0 and (pm / "boundary").is_file(), r.stdout[-400:] + r.stderr[-400:]
    return make_cell("A2", C.MESH, "polymesher",
                     outputs={"foam_case": str(foam), "patches": [{"name": "inlet", "type": "inlet"}, {"name": "outlet", "type": "outlet"},
                                                                   {"name": "walls", "type": "wall"},
                                                                   {"name": "frontBack", "type": "empty"}]})


REAL_CASE = {"fluid": {"rho": 1.0, "mu": 0.01}, "boundaries": {"inlet": {"velocity_magnitude": 0.1}},
             "control": {"iterations": 400}}


def test_real_binary_end_to_end_setup_solution_results(tmp_path, op_env):
    st = tsettings()                                          # ikili yalnız MTAGWB_OSCAR_PRIVATE_EXE'den
    assert opc.solver_exe(st) == str(op_env)
    mesh = box_mesh(tmp_path, op_env)
    # --- Kurulum
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": REAL_CASE})
    sctx = make_ctx(cell, tmp_path / "stp", inputs=[mesh], tool_settings=st)
    seng = OscarPrivateSetupEngine()
    assert seng.validate(sctx) == []
    sres = seng.update(sctx)
    assert sres.ok, sres.message
    assert any("KONTROL TAMAM" in x for x in sctx.lines)             # gerçek --check çalıştı
    # not: çözücünün kendi --write-mesh çıktısında owner başlığında 'note nCells' yok -> Kurulum 'cells' çıktısı None (bkz. rapor)
    assert "cells" in sres.outputs
    cell.outputs = sres.outputs
    # --- Çözüm
    lines: list[str] = []
    scell = make_cell("A4", C.SOLUTION, "oscar_private_solution", settings={"log_every": 20})
    ctx = make_ctx(scell, tmp_path / "sol", inputs=[cell], tool_settings=st, log=lines.append)
    sol = OscarPrivateSolutionEngine()
    assert sol.validate(ctx) == []
    r = sol.update(ctx)
    assert r.ok, r.message
    m = r.out_params
    assert r.outputs["status"] == "converged" and m["converged"] == 1.0 and 5 < m["iterations_done"] < 400
    assert m["cells"] == 192.0
    assert m["inlet_mass_flow"] == pytest.approx(1.0 * 0.1 * 0.1 * 0.01, rel=1e-6)          # rho*U*A
    assert m["pressure_drop"] == pytest.approx(12 * 0.01 * 0.1 * 1.0 / 0.1 ** 2, rel=0.05)  # Poiseuille 12 mu U L / H^2
    assert m["inlet.mass_flow"] == pytest.approx(-m["outlet.mass_flow"], rel=1e-6)
    assert m["inlet.p_avg"] > m["outlet.p_avg"] and "frontBack.mass_flow" not in m
    assert len([x for x in lines if x.startswith("Iter")]) <= m["iterations_done"] / 20 + 3      # seyreltildi
    for k in ("result_vtu", "boundary_vtp", "residuals_csv", "summary"):
        assert Path(r.outputs[k]).is_file() and Path(r.outputs[k]).stat().st_size > 0, k
    assert not stop_leftovers(Path(r.outputs["case_dir"]))
    # İP-F4: FoamStudio'nun sonuçları görebileceği dosyalar (vaka kökünde <N>/ alanları, kalıntı geçmişi, .foam, raporlar)
    cd = Path(r.outputs["case_dir"])
    n = int(m["iterations_done"])
    assert r.outputs["latest_time"] == str(n) and (cd / str(n) / "U").is_file() and (cd / str(n) / "p").is_file()
    hist = json.loads((cd / "foamstudio_residuals.json").read_text(encoding="utf-8"))
    assert len(hist) == n and hist[-1]["i"] == n and "continuity" in hist[-1]["r"] and "x-velocity" in hist[-1]["r"]
    assert json.loads((cd / "foamstudio.json").read_text(encoding="utf-8"))["iteration_count"] == n
    assert Path(r.outputs["foam_file"]) == cd / "case.foam" and (cd / "case.foam").is_file()
    oc = json.loads((cd / "case.json").read_text(encoding="utf-8"))["output"]["foam"]
    assert oc["enabled"] is True and Path(oc["case_dir"]) == cd.resolve()
    for fo in ("p_inlet", "mdot_inlet", "p_outlet"):                       # FoamStudio otomatik raporları (İP-F2)
        assert (cd / "postProcessing" / fo / "0" / "surfaceFieldValue.dat").is_file(), fo
    # --- Sonuçlar
    scell.outputs = r.outputs
    rcell = make_cell("A5", C.RESULTS, "oscar_private_results")
    rres = OscarPrivateResultsEngine().update(make_ctx(rcell, tmp_path / "res", inputs=[scell], tool_settings=st))
    assert rres.ok, rres.message
    for k in ("pressure_drop", "iterations_done", "inlet_mass_flow"):
        assert rres.out_params[k] == pytest.approx(m[k])
    # postProcessing raporu (FoamStudio kuralı: mdot içeri +, hacimsel debi x rho) summary ile tutarlı
    assert rres.out_params["mdot_inlet"] == pytest.approx(m["inlet_mass_flow"], rel=1e-3)
    assert Path(rres.outputs["report_csv"]).is_file()
    # iterasyon üst sınırı Çözüm parametresiyle düşürülür
    scell2 = make_cell("A4", C.SOLUTION, "oscar_private_solution")
    r2 = OscarPrivateSolutionEngine().update(make_ctx(scell2, tmp_path / "sol2", inputs=[cell], params={"iterations": 3},
                                                      tool_settings=st))
    assert r2.ok and r2.out_params["iterations_done"] == 3.0 and r2.outputs["status"] == "max_iterations"


def test_real_binary_setup_errors_and_check(tmp_path, op_env):
    st = tsettings()
    mesh = box_mesh(tmp_path, op_env, n=(4, 2, 1))
    # desteklenmeyen FoamStudio seçeneği -> Workbench ön denetimi (alan yolu)
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"model": {"models": {"species": "fgm"}}})
    res = OscarPrivateSetupEngine().update(make_ctx(cell, tmp_path / "s1", inputs=[mesh], tool_settings=st))
    assert not res.ok and "models.species" in res.message
    # Workbench'in yazdığı vakayı çözücü kendisi de kabul eder (uyarısız): sözleşme uyumu
    cell2 = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": REAL_CASE})
    ok = OscarPrivateSetupEngine().update(make_ctx(cell2, tmp_path / "s2", inputs=[mesh], tool_settings=st))
    assert ok.ok, ok.message
    r = subprocess.run([str(op_env), ok.outputs["case_file"], "--check"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "KONTROL TAMAM" in r.stdout and "UYARI" not in r.stdout, r.stdout
    # çözücü ön denetimi hatayı yakalar ve Workbench iletir (vakayı çözücünün reddettiği değerle bozan sahte çeviri)
    import workbench.engines.setup_oscar_private as SP
    real = SP.translate

    def bad(model, patches, settings=None):
        case, issues = real(model, patches, settings)
        case["physics"]["turbulence"] = "xyz"
        return case, issues
    SP.translate = bad
    try:
        cell3 = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": REAL_CASE})
        res3 = OscarPrivateSetupEngine().update(make_ctx(cell3, tmp_path / "s3", inputs=[mesh], tool_settings=st))
    finally:
        SP.translate = real
    assert not res3.ok and res3.message.startswith("Vaka denetimi başarısız:") and "turbulence" in res3.message


def test_real_binary_divergence_and_stop_file_cleanup(tmp_path, op_env):
    st = tsettings()
    mesh = box_mesh(tmp_path, op_env)
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": REAL_CASE})
    sres = OscarPrivateSetupEngine().update(make_ctx(cell, tmp_path / "stp", inputs=[mesh], tool_settings=st))
    assert sres.ok
    cell.outputs = sres.outputs
    cd = Path(sres.outputs["case_dir"])
    # eski durdurma dosyaları Kurulum dizininde duruyor: yeni koşu 1. iterasyonda DURMAMALI
    (cd / opc.STOP_FILE).write_text("eski")
    (cd / "results").mkdir(exist_ok=True)
    (cd / "results" / opc.STOP_FILE).write_text("eski")
    r = OscarPrivateSolutionEngine().update(make_ctx(make_cell("A4", C.SOLUTION, "oscar_private_solution"), tmp_path / "sol",
                                                     inputs=[cell], params={"iterations": 30}, tool_settings=st))
    assert r.ok and r.out_params["iterations_done"] > 1 and r.outputs["status"] != "stopped"
    assert not stop_leftovers(Path(r.outputs["case_dir"]))
    # gerçek çözücünün hatası (vakayı bozarak): "OSCAR Private hatası: ..." ve Kurulum vakası bozulmaz
    broken = json.loads((cd / "case.json").read_text())
    broken["mesh"]["path"] = "constant/yok_polyMesh"
    bcell = setup_cell_with_case(tmp_path, broken, name="brk")
    bcell.outputs["case_dir"] = str(tmp_path / "brk" / "case")
    shutil.rmtree(tmp_path / "brk" / "case" / "constant")
    rb = OscarPrivateSolutionEngine().update(make_ctx(make_cell("A4", C.SOLUTION, "oscar_private_solution"), tmp_path / "solb",
                                                      inputs=[bcell], tool_settings=st))
    assert not rb.ok and rb.message.startswith("OSCAR Private hatası: ") and len(rb.message) > len("OSCAR Private hatası: ")


def test_real_binary_cancel_within_5s_and_cleanup(tmp_path, op_env):
    st = tsettings()
    mesh = box_mesh(tmp_path, op_env, n=(160, 60, 1), name="big")
    big = {"fluid": {"rho": 1.0, "mu": 0.01}, "boundaries": {"inlet": {"velocity_magnitude": 0.1}},
           "control": {"iterations": 5_000_000, "tolerance": {"U": 1e-30, "p": 1e-30, "T": 1e-30, "continuity": 1e-30}}}
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": big})
    sres = OscarPrivateSetupEngine().update(make_ctx(cell, tmp_path / "stp", inputs=[mesh], tool_settings=st))
    assert sres.ok, sres.message
    cell.outputs = sres.outputs
    cancel = threading.Event()
    started = threading.Event()
    n = [0]

    def log(line):
        if line.startswith("Iter"):
            n[0] += 1
            if n[0] >= 3:
                started.set()
    box = {}
    ctx = make_ctx(make_cell("A4", C.SOLUTION, "oscar_private_solution", settings={"log_every": 1000}), tmp_path / "sol",
                   inputs=[cell], tool_settings=st, cancel=cancel, log=log)

    def go():
        box["r"] = OscarPrivateSolutionEngine().update(ctx)
    t = threading.Thread(target=go)
    t.start()
    assert started.wait(60), "gerçek çözücü iterasyon basmadı"
    t0 = time.monotonic()
    cancel.set()
    t.join(30)
    dt = time.monotonic() - t0
    assert not t.is_alive()
    print(f"[gerçek ikili iptal süresi: {dt:.2f} s]")
    r = box["r"]
    assert not r.ok and r.message == "İptal edildi"
    assert dt <= 5.0, f"iptal {dt:.2f} s"
    case_dir = tmp_path / "sol" / "case"
    assert not stop_leftovers(case_dir)
    time.sleep(0.3)
    assert not _procs_with(str(tmp_path / "sol")), "çözücü süreci arkada kaldı"
    # iptalden sonra aynı hücre temiz yeniden koşabilir (eski durdurma dosyası yeni koşuyu durdurmaz)
    r2 = OscarPrivateSolutionEngine().update(make_ctx(make_cell("A4", C.SOLUTION, "oscar_private_solution"), tmp_path / "sol",
                                                      inputs=[cell], params={"iterations": 5}, tool_settings=st))
    assert r2.ok and r2.out_params["iterations_done"] == 5.0
    assert not stop_leftovers(tmp_path / "sol" / "case")


# =============================================================================================== 16) D-2 / Dalga 2: İP-5d, B2, B4, B6, B7
# --- İP-5d: Sonuçlar hücresi OpenFOAM Çözüm/Sonuçlar girişini reddeder (share açığının Sonuçlar tarafı kapandı)
def _foam_solution(tmp: Path, uid="C2"):
    return make_cell(uid, C.SOLUTION, "oscar_solution", outputs={"case_dir": str(tmp), "metrics": {"pressure_drop": 3.0}})


def _private_solution(tmp: Path, uid="B2", dp=7.0):
    return make_cell(uid, C.SOLUTION, "oscar_private_solution",
                     outputs={"case_dir": str(tmp), "metrics": {"pressure_drop": dp}})


def test_results_guard_validate_update_and_no_side_effects(tmp_path):
    eng = OscarPrivateResultsEngine()
    cell = make_cell("C3", C.RESULTS, "oscar_private_results")
    ctx = make_ctx(cell, tmp_path / "res", inputs=[_foam_solution(tmp_path)], tool_settings=tsettings())
    msgs = eng.validate(ctx)
    assert len(msgs) == 1 and msgs[0].startswith("C2: OpenFOAM Çözüm hücresi OSCAR Private Sonuçlar hücresine bağlanamaz")
    res = eng.update(ctx)
    assert not res.ok and "OpenFOAM Çözüm hücresi OSCAR Private Sonuçlar hücresine bağlanamaz" in res.message
    assert not (tmp_path / "res").exists() or not any((tmp_path / "res").iterdir())          # rapor/CSV yazılmadı
    assert not res.outputs and not res.out_params


def test_results_guard_rejects_foreign_results_cell_and_mixed_inputs(tmp_path):
    eng = OscarPrivateResultsEngine()
    foreign_res = make_cell("C5", C.RESULTS, "oscar_results", outputs={"metrics": {"a": 1.0}})
    ctx = make_ctx(make_cell("C6", C.RESULTS, "oscar_private_results"), tmp_path / "r1", inputs=[foreign_res],
                   tool_settings=tsettings())
    assert [m.split(":")[0] for m in eng.validate(ctx)] == ["C5"] and "OpenFOAM Sonuçlar hücresi" in eng.validate(ctx)[0]
    assert not eng.update(ctx).ok
    # karışık: biri Private (geçerli), biri OpenFOAM (yabancı) -> yine reddedilir ve yalnız yabancı adı geçer
    mixed = make_ctx(make_cell("C7", C.RESULTS, "oscar_private_results"), tmp_path / "r2",
                     inputs=[_private_solution(tmp_path), _foam_solution(tmp_path, "C9")], tool_settings=tsettings())
    m = eng.validate(mixed)
    assert len(m) == 1 and m[0].startswith("C9:")
    r = eng.update(mixed)
    assert not r.ok and "C9" in r.message and "B2" not in r.message


def test_results_guard_accepts_private_inputs(tmp_path):
    eng = OscarPrivateResultsEngine()
    ctx = make_ctx(make_cell("B3", C.RESULTS, "oscar_private_results"), tmp_path / "res", inputs=[_private_solution(tmp_path)],
                   tool_settings=tsettings())
    assert eng.validate(ctx) == []
    r = eng.update(ctx)
    assert r.ok and r.out_params["pressure_drop"] == 7.0
    prev = make_cell("B4", C.RESULTS, "oscar_private_results", outputs={"metrics": {"pressure_drop": 5.0}})
    ctx2 = make_ctx(make_cell("B5", C.RESULTS, "oscar_private_results"), tmp_path / "res2", inputs=[prev], tool_settings=tsettings())
    assert eng.validate(ctx2) == [] and eng.update(ctx2).ok                     # Private Sonuçlar -> Private Sonuçlar karşılaştırma


def test_results_guard_does_not_loosen_solution_guard(tmp_path):
    """Çözüm tarafındaki mevcut koruma (kardeş) hâlâ çalışıyor: iki taraf aynı ailedir."""
    foam_setup = make_cell("C1", C.SETUP, "oscar_setup", outputs={"case_dir": str(tmp_path), "solver": "simpleFoam"})
    exe = stub_exe(tmp_path)
    _e, ctx, res = run_solution(tmp_path, foam_setup, exe)
    assert not res.ok and not stub_calls(exe)


# --- B2: Kurulum outputs["cells"] üç kaynaktan
def _write_label_list(path: Path, vals, *, binary=False, label_bits=32, note=None):
    import struct
    hdr = ["FoamFile", "{", "    version     2.0;", f"    format      {'binary' if binary else 'ascii'};"]
    if binary:
        hdr.append(f'    arch        "LSB;label={label_bits};scalar=64";')
    hdr += ["    class       labelList;", f"    object      {path.name};"]
    if note:
        hdr.append(f'    note        "{note}";')
    hdr += ["}", ""]
    head = ("\n".join(hdr) + f"\n{len(vals)}\n(").encode("latin-1")
    if binary:
        body = struct.pack(f"<{len(vals)}{'i' if label_bits == 32 else 'q'}", *vals)
    else:
        body = ("\n" + "\n".join(str(v) for v in vals) + "\n").encode()
    path.write_bytes(head + body + b")\n")


def _plain_mesh(tmp: Path, owner, neighbour, **kw) -> object:
    """Yama + owner/neighbour içeriği verilen (başlıkta nCells notu OLMAYAN) ağ hücresi."""
    cell = mesh_cell(tmp)
    pm = Path(cell.outputs["foam_case"]) / "constant" / "polyMesh"
    _write_label_list(pm / "owner", owner, **kw)
    _write_label_list(pm / "neighbour", neighbour, **kw)
    for n in ("faces", "points"):                                                           # `note` hiçbir dosyada kalmasın
        f = pm / n
        f.write_text(re.sub(r"\n\s*note\s+\"[^\"]*\";", "", f.read_text(encoding="utf-8")), encoding="utf-8")
    assert read_counts(pm.parent.parent) == {}
    return cell


def test_cells_from_check_output_parsing():
    f = opc.cells_from_check_output
    assert f(["UYARI: x", "KONTROL TAMAM: vaka.json (192 hücre, 4 yama)"]) == 192
    assert f(["KONTROL TAMAM: (1 hücre"]) == 1 and f(["KONTROL TAMAM: stub"]) is None
    assert f(["192 hücre ama KONTROL yok"]) is None and f([]) is None and f(None) is None
    assert f(["KONTROL TAMAM: a (5 hücre", "KONTROL TAMAM: b (9 hücre"]) == 5            # ilk eşleşme


@pytest.mark.parametrize("binary,bits", [(False, 32), (True, 32), (True, 64)])
def test_count_cells_from_mesh_formats(tmp_path, binary, bits):
    pm = tmp_path / "constant" / "polyMesh"
    pm.mkdir(parents=True)
    _write_label_list(pm / "owner", [0, 0, 1, 2, 4, 9], binary=binary, label_bits=bits)
    _write_label_list(pm / "neighbour", [1, 2, 3, 5], binary=binary, label_bits=bits)
    assert opc.count_cells_from_mesh(tmp_path) == 10                                       # max(9, 5) + 1
    _write_label_list(pm / "owner", [0, 1], binary=binary, label_bits=bits)
    _write_label_list(pm / "neighbour", [1, 77], binary=binary, label_bits=bits)
    assert opc.count_cells_from_mesh(tmp_path) == 78                                       # neighbour da sayılır
    (pm / "owner").unlink()
    assert opc.count_cells_from_mesh(tmp_path) == 78                                       # yalnız neighbour
    (pm / "neighbour").unlink()
    assert opc.count_cells_from_mesh(tmp_path) is None


def test_count_cells_from_mesh_ignores_note_and_handles_garbage(tmp_path):
    pm = tmp_path / "constant" / "polyMesh"
    pm.mkdir(parents=True)
    _write_label_list(pm / "owner", [0, 3], note="nPoints:9  nCells:999  nFaces:1  nInternalFaces:1")
    _write_label_list(pm / "neighbour", [1])
    assert opc.count_cells_from_mesh(tmp_path) == 4                                        # başlık notuna bağlı değil
    _write_label_list(pm / "owner", [])
    _write_label_list(pm / "neighbour", [])
    assert opc.count_cells_from_mesh(tmp_path) is None                                     # boş listeler
    (pm / "owner").write_bytes(b"FoamFile\n{\n format binary;\n}\n3\n(\x00\x01)")           # kesik ikili veri
    (pm / "neighbour").write_text("rastgele metin")
    assert opc.count_cells_from_mesh(tmp_path) is None
    assert opc.count_cells_from_mesh(tmp_path / "yok") is None


def test_setup_cells_prefers_check_output(tmp_path):
    exe = stub_exe(tmp_path, check_out="KONTROL TAMAM: stub (77 hücre, 3 yama)")
    mesh = mesh_cell(tmp_path)                                                              # owner notu nCells:4 der
    _e, ctx, res = run_setup(tmp_path, mesh, exe, case=default_bc())
    assert res.ok, res.message
    assert res.outputs["cells"] == 77                                                       # --check çıktısı notu yener


def test_setup_cells_falls_back_to_owner_note(tmp_path):
    exe = stub_exe(tmp_path, check_out="KONTROL TAMAM: stub")                                # sayı yok
    _e, ctx, res = run_setup(tmp_path, mesh_cell(tmp_path), exe, case=default_bc())
    assert res.ok and res.outputs["cells"] == 4                                             # write_minimal_polymesh: nCells:4


@pytest.mark.parametrize("binary,bits", [(False, 32), (True, 32), (True, 64)])
def test_setup_cells_falls_back_to_owner_neighbour_maximum(tmp_path, binary, bits):
    exe = stub_exe(tmp_path, check_out="KONTROL TAMAM: stub")
    mesh = _plain_mesh(tmp_path, [0, 0, 1, 1, 2, 7], [1, 2, 3, 6], binary=binary, label_bits=bits)
    _e, ctx, res = run_setup(tmp_path, mesh, exe, case=default_bc())
    assert res.ok, res.message
    assert res.outputs["cells"] == 8


def test_setup_cells_none_when_no_source_and_setup_still_ok(tmp_path):
    exe = stub_exe(tmp_path, check_out="KONTROL TAMAM: stub")
    mesh = _plain_mesh(tmp_path, [], [])
    _e, ctx, res = run_setup(tmp_path, mesh, exe, case=default_bc())
    assert res.ok and res.outputs["cells"] is None


def test_setup_check_cells_wins_even_when_old_binary_skips_check(tmp_path):
    exe = stub_exe(tmp_path, check_rc=2, check_out="HATA: bilinmeyen bayrak '--check'")     # --check yok -> sayı yok
    mesh = _plain_mesh(tmp_path, [0, 1, 2], [1, 2, 3])
    _e, ctx, res = run_setup(tmp_path, mesh, exe, case=default_bc())
    assert res.ok and res.outputs["cells"] == 4                                             # owner/neighbour kaynağı


def test_real_binary_setup_cells_count_is_exact(tmp_path, op_env):
    st = tsettings()
    mesh = box_mesh(tmp_path, op_env, n=(24, 8, 1))
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": REAL_CASE})
    ctx = make_ctx(cell, tmp_path / "stp", inputs=[mesh], tool_settings=st)
    res = OscarPrivateSetupEngine().update(ctx)
    assert res.ok, res.message
    assert res.outputs["cells"] == 192                                                      # 24*8*1
    chk = opc.cells_from_check_output(["KONTROL TAMAM: x (192 hücre"])
    assert chk == 192
    # üç kaynağın üçü de gerçek ağda aynı sayıyı verir
    case_dir = Path(res.outputs["case_dir"])
    assert opc.count_cells_from_mesh(case_dir) == 192
    assert read_counts(case_dir).get("nCells", 192) == 192


# --- B4: zarif durdurma bekleme süresi
def test_stop_wait_constant_is_4s():
    assert opc.STOP_WAIT_S == 4.0


def test_cancel_stubborn_solver_total_within_5s(tmp_path):
    exe = stub_exe(tmp_path, behavior="stubborn", sleep=0.05)
    res, dt, case_dir = _cancel_run(tmp_path, exe)
    assert not res.ok and res.message == "İptal edildi"
    assert 3.9 <= dt <= 5.0, f"iptal {dt:.2f} s (4 s zarif bekleme + öldürme, toplam ≤ 5 s olmalı)"
    assert not stop_leftovers(case_dir)


# --- B6: sahte Private çıktıları
def test_fake_private_outputs_have_no_openfoam_leftovers(tmp_path):
    p = _project(tmp_path, fake=True)
    a = p.add_system("fluid_flow_private")
    (tmp_path / "m.pcad").write_text("{}")
    p.set_cell_settings("A1", {"pcad": str(tmp_path / "m.pcad")})
    up = Updater(p, p.engines, log=lambda lvl, t: None, settings=S.WorkbenchSettings())
    assert up.update_system(a.id)
    setup, sol, res = (p.cells[u] for u in a.cells[2:])
    for c in (setup, sol, res):
        assert "model" not in c.outputs, (c.engine_id, sorted(c.outputs))
    assert not (Path(setup.outputs["case_dir"]) / "foamstudio.json").exists()
    assert not (Path(sol.outputs["case_dir"]) / "foamstudio.json").exists()
    assert Path(setup.outputs["case_file"]).is_file() and Path(sol.outputs["case_file"]).name == "case.json"
    rd = Path(sol.outputs["results_dir"])
    assert rd.is_dir() and Path(sol.outputs["summary"]) == rd / "summary.json" and Path(sol.outputs["summary"]).is_file()
    summ = json.loads(Path(sol.outputs["summary"]).read_text(encoding="utf-8"))
    assert summ["schema"] == "oscar-private-result/1" and summ["status"] == sol.outputs["status"]
    assert summ["global"]["pressure_drop"] == pytest.approx(sol.outputs["metrics"]["pressure_drop"])


# --- B7: sıfır hız/debi geçerli; None/eksik "tanımlı değil"; NaN/sonsuz, negatif, sayı olmayan ayrı iletiler
PATCH_DICTS = [{"name": "inlet", "type": "", "foam_type": "patch"}, {"name": "outlet", "type": "", "foam_type": "patch"},
               {"name": "walls", "type": "", "foam_type": "wall"}, {"name": "frontBack", "type": "", "foam_type": "empty"}]


def _build(case_bc, params=None, patches=None):
    return opc.build_case({"boundaries": case_bc}, params, patches or PATCH_DICTS)


@pytest.mark.parametrize("val", [0, 0.0, "0", "0.0", -0.0])
def test_b7_zero_velocity_is_valid(val):
    case, missing, _s = _build({"inlet": {"velocity_magnitude": val}})
    assert missing == []
    assert float(case["boundaries"]["inlet"]["velocity_magnitude"]) == 0.0


def test_b7_zero_mass_flow_is_valid():
    case, missing, _s = _build({"inlet": {"type": "mass-flow-inlet", "mass_flow": 0.0}})
    assert missing == [] and case["boundaries"]["inlet"]["mass_flow"] == 0.0


@pytest.mark.parametrize("bc", [{}, {"velocity_magnitude": None}, {"velocity_magnitude": ""}, {"velocity_magnitude": "   "}])
def test_b7_missing_velocity_is_undefined(bc):
    _c, missing, _s = _build({"inlet": bc})
    assert missing == ["giriş 'inlet': hız tanımlı değil (boundaries.inlet.velocity)"]


def test_b7_missing_mass_flow_is_undefined():
    _c, missing, _s = _build({"inlet": {"type": "mass-flow-inlet"}})
    assert missing == ["giriş 'inlet': kütle debisi tanımlı değil (boundaries.inlet.mass_flow)"]


def test_b7_velocity_vector_counts_as_defined():
    _c, missing, _s = _build({"inlet": {"velocity": [1, 0, 0]}})
    assert missing == []


@pytest.mark.parametrize("val,frag", [(float("nan"), "geçersiz (NaN/sonsuz)"), (float("inf"), "geçersiz (NaN/sonsuz)"),
                                      (-float("inf"), "geçersiz (NaN/sonsuz)"), ("nan", "geçersiz (NaN/sonsuz)"),
                                      (-1.0, "negatif olamaz: -1"), ("-2.5", "negatif olamaz: -2.5"),
                                      ("abc", "sayı değil: 'abc'"), ([1, 2], "sayı değil"), ({"a": 1}, "sayı değil")])
def test_b7_bad_velocity_values_have_distinct_messages(val, frag):
    _c, missing, _s = _build({"inlet": {"velocity_magnitude": val}})
    assert len(missing) == 1 and frag in missing[0] and "tanımlı değil" not in missing[0], missing
    assert missing[0].startswith("giriş 'inlet': hız ") and missing[0].endswith("(boundaries.inlet.velocity)")


def test_b7_three_failure_classes_are_pairwise_distinct():
    msgs = {kind: _build({"inlet": {"velocity_magnitude": v}})[1][0] for kind, v in
            (("none", None), ("nan", float("nan")), ("neg", -3.0), ("str", "x"))}
    assert len(set(msgs.values())) == 4
    assert "tanımlı değil" in msgs["none"] and "NaN" in msgs["nan"] and "negatif" in msgs["neg"] and "sayı değil" in msgs["str"]


def test_b7_inlet_value_problem_has_alt_and_direct_cases():
    f = opc._inlet_value_problem
    assert f("i", "hız", None, "k") == "giriş 'i': hız tanımlı değil (k)"
    assert f("i", "hız", None, "k", has_alt=True) is None and f("i", "hız", "", "k", has_alt=True) is None
    assert f("i", "hız", 0.0, "k") is None and f("i", "hız", 5, "k") is None and f("i", "hız", "2,5", "k") is not None
    assert f("i", "hız", float("nan"), "k", has_alt=True) is not None                       # alternatif NaN'ı örtmez
    assert f("i", "hız", -1, "k", has_alt=True) is not None


def test_b7_nz_keeps_zero_and_defaults_missing():
    assert opc._nz(0.0, 3.0) == 0.0 and opc._nz(0, 3.0) == 0.0 and opc._nz("0", 3.0) == 0.0
    assert opc._nz(None, 3.0) == 3.0 and opc._nz("abc", 3.0) == 3.0 and opc._nz([], 3.0) == 3.0
    assert opc._nz(2.5, 3.0) == 2.5 and opc._nz(-1, 3.0) == -1.0


def test_b7_parameter_records_keep_zero_values():
    case, _m, summary = _build({"inlet": {"velocity_magnitude": 0.0, "temperature": 0.0},
                                "outlet": {"pressure": 0.0, "temperature": 0.0}})
    recs = {r["key"]: r["value"] for r in opc.case_parameter_records(case, summary)}
    assert recs["boundaries.inlet.velocity"] == 0.0
    assert recs["boundaries.inlet.temperature"] == 0.0                                      # 300 varsayılanına dönmemeli
    assert recs["boundaries.outlet.pressure"] == 0.0 and "boundaries.outlet.temperature" not in recs
    case2, _m2, s2 = _build({"inlet": {"type": "mass-flow-inlet", "mass_flow": 0.0}})
    assert {r["key"]: r["value"] for r in opc.case_parameter_records(case2, s2)}["boundaries.inlet.mass_flow"] == 0.0


def test_b7_zero_velocity_param_override_and_ignored_for_wrong_type():
    case, missing, _s = _build({"inlet": {"velocity_magnitude": 2.0}}, params={"boundaries.inlet.velocity": 0.0})
    assert missing == [] and case["boundaries"]["inlet"]["velocity_magnitude"] == 0.0
    logs = []
    opc.build_case({"boundaries": {"inlet": {"type": "mass-flow-inlet", "mass_flow": 1.0}}},
                   {"boundaries.inlet.velocity": 0.0}, PATCH_DICTS, log=logs.append)
    assert any("hız girişi değil" in l for l in logs)


def test_b7_setup_engine_accepts_zero_velocity_and_reports_bad_values(tmp_path):
    """İP-F4: eski ayar FoamStudio modeline çevrilir; sıfır hız geçerli, sayı olmayan / NaN değer FoamStudio varsayılanıyla
    değiştirilir ve çeviri notu yazılır; negatif hız FoamStudio gibi büyüklük olarak alınır."""
    exe = stub_exe(tmp_path)
    eng, ctx, res = run_setup(tmp_path, mesh_cell(tmp_path), exe, case=default_bc(0.0))
    assert res.ok, res.message
    assert written_case(res)["boundaries"]["inlet"]["velocity_magnitude"] == 0.0
    assert eng.validate(ctx) == []
    for i, (v, want) in enumerate([(None, 1.0), (float("nan"), 1.0), (-1.0, 1.0), ("x", 1.0)]):
        e2, c2, r2 = run_setup(tmp_path, mesh_cell(tmp_path, name=f"m{i}"), exe,
                               case={"boundaries": {"inlet": {"velocity_magnitude": v}}}, wd=f"s{i}")
        assert r2.ok, r2.message
        assert written_case(r2)["boundaries"]["inlet"]["velocity_magnitude"] == want
        if v != -1.0:
            assert any("giriş hızı tanımsızdı" in x for x in c2.lines)


# =============================================================================================== 17) İP-F4: FoamStudio kopyası
PRIVATE_GUI = REPO / "bilesenler" / "oscar_private" / "GUI"


def _fake_py(tmp: Path) -> Path:
    p = tmp / "oscar_env" / "python"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x")
    return p


def test_f4_foamstudio_modules_come_from_private_copy_and_no_openfoam_needed(tmp_path, monkeypatch):
    import workbench.engines.setup_oscar as so
    import workbench.engines.oscar_common as oc
    monkeypatch.setattr(so, "find_installation", lambda *a, **k: pytest.fail("OpenFOAM aranmamalı"))
    monkeypatch.setattr(oc, "find_installation", lambda *a, **k: pytest.fail("OpenFOAM aranmamalı"))
    fs = opc.load_private_foamstudio(tsettings())
    assert Path(fs.model.__file__).resolve().is_relative_to(PRIVATE_GUI.resolve())
    exe = stub_exe(tmp_path)
    _e, ctx, res = run_setup(tmp_path, mesh_cell(tmp_path), exe, case=default_bc(2.0))
    assert res.ok, res.message
    import foamstudio.core.model as fm
    assert Path(fm.__file__).resolve().is_relative_to(PRIVATE_GUI.resolve())
    # OSCAR motoru kendi kopyasını yeniden yükleyebilir (karışma yok)
    fo = oc.load_foamstudio(settings())
    assert Path(fo.model.__file__).resolve().is_relative_to((REPO / "bilesenler" / "oscar" / "GUI").resolve())


def test_f4_setup_edit_launches_private_foamstudio_with_designloop_save_to(tmp_path, monkeypatch):
    import workbench.engines.setup_oscar_private as sop
    exe = stub_exe(tmp_path)
    seen = {}

    def fake_launch(cmd, env=None, cwd=None, **kw):
        seen.update(cmd=list(cmd), env=env, cwd=cwd)
        return "PROC"
    monkeypatch.setattr(sop, "launch_gui", fake_launch)
    py = _fake_py(tmp_path)
    # desteklenmeyen seçenek olsa da (Spalart-Allmaras) düzenleyici açılır: FoamStudio'da düzeltilebilsin
    cell = make_cell("A3", C.SETUP, "oscar_private_setup",
                     settings={"model": {"models": {"viscous": {"model": "spalart-allmaras"}}}})
    ctx = make_ctx(cell, tmp_path / "stp", inputs=[mesh_cell(tmp_path)], tool_settings=tsettings(exe, solver_python=str(py)))
    eng = OscarPrivateSetupEngine()
    stale = eng.save_path(ctx)
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("{}")
    assert eng.edit(ctx) == "PROC"
    cmd = seen["cmd"]
    assert cmd[0] == str(py) and Path(cmd[1]) == PRIVATE_GUI / "run_foamstudio.py"
    assert Path(cmd[2]) == ctx.workdir / "case" and cmd[3] == "--no-launcher"
    assert seen["env"]["DESIGNLOOP_SAVE_TO"] == str(eng.save_path(ctx)) and not stale.exists()
    assert seen["env"]["MTAGWB_OSCAR_PRIVATE_EXE"] == str(exe) and Path(seen["cwd"]) == PRIVATE_GUI
    assert (ctx.workdir / "case" / "foamstudio.json").is_file()
    assert any("models.viscous.model" in l for l in ctx.lines)
    # kayıt (FoamStudio "Save for designLoop") hücre ayarına döner
    stale.write_text(json.dumps({"format": "oscar-case-model/1", "model": {"run": {"iterations": 12}}, "solver": "x"}))
    assert eng.collect_edit(ctx)["model"] == {"run": {"iterations": 12}}


def test_f4_fluent_mesh_rejected(tmp_path):
    eng = OscarPrivateSetupEngine()
    ext = _c(C.EXTERNAL_DATA, "external_data", outputs={"fluent_msh": str(tmp_path / "a.msh")})
    assert not eng.accepts(ext)
    (tmp_path / "a.msh").write_text("x")
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={})
    ctx = make_ctx(cell, tmp_path / "stp", inputs=[ext], tool_settings=tsettings(stub_exe(tmp_path)))
    res = eng.update(ctx)
    assert not res.ok and "Fluent .msh" in res.message
    assert any("Fluent .msh" in m for m in eng.validate(ctx))


def test_f4_legacy_case_migrated_once_with_notes(tmp_path):
    exe = stub_exe(tmp_path)
    legacy = {"physics": {"energy": True, "turbulence": "k-omega-sst"}, "fluid": {"rho": 1.1, "mu": 2e-5, "zz": 1},
              "boundaries": {"inlet": {"type": "mass-flow-inlet", "mass_flow": 0.2, "temperature": 320.0},
                             "walls": {"thermal": "convection", "htc": 15.0, "t_inf": 280.0}, "hayalet": {"type": "wall"}},
              "numerics": {"convection": "upwind", "relax": {"p": 0.2}}, "control": {"iterations": 33,
                                                                                    "tolerance": {"p": 1e-5}},
              "ekstra": {}}
    eng, ctx, res = run_setup(tmp_path, mesh_cell(tmp_path), exe, case=legacy)
    assert res.ok, res.message
    model = ctx.cell.settings["model"]
    assert ctx.cell.settings["case"] == legacy                                   # eski ayar silinmez
    b = {x["name"]: x for x in model["boundaries"]}
    assert b["inlet"]["zone_type"] == "mass-flow-inlet" and b["inlet"]["mass_flow"] == 0.2
    assert b["walls"]["thermal_condition"] == "convection" and b["walls"]["free_stream_temperature"] == 280.0
    assert model["models"]["viscous"] == {"model": "k-omega", "kw_variant": "sst"} and model["run"]["iterations"] == 33
    out = written_case(res)
    assert out["physics"] == {"flow": True, "energy": True, "turbulence": "k-omega-sst"}
    assert out["numerics"]["convection"] == "upwind" and out["numerics"]["relax"]["p"] == 0.2
    assert out["control"]["tolerance"]["p"] == 1e-5 and out["fluid"]["rho"] == 1.1
    assert out["boundaries"]["walls"]["thermal"] == "convection" and out["boundaries"]["walls"]["htc"] == 15.0
    notes = "\n".join(ctx.lines)
    assert "MiHAD CFD modeline çevrildi" in notes
    for frag in ("fluid.zz", "hayalet", "'ekstra'"):
        assert frag in notes, frag
    # ikinci güncelleme yeniden çevirmez (model artık var)
    ctx.lines.clear()
    res2 = eng.update(ctx)
    assert res2.ok and not any("çevrildi" in l for l in ctx.lines)


def test_f4_solution_retranslates_cleans_copy_and_edit_opens_copy(tmp_path, monkeypatch):
    import workbench.engines.solution_oscar_private as solp
    exe = stub_exe(tmp_path)
    _e, sctx, sres = run_setup(tmp_path, mesh_cell(tmp_path), exe, case=default_bc(1.0))
    assert sres.ok
    scell = sctx.cell
    scell.outputs = sres.outputs
    sd = Path(sres.outputs["case_dir"])
    # FoamStudio'da Workbench dışında kaydedilmiş değişiklik (iterasyon) Çözüm'de yeniden çeviriyle alınır
    md = json.loads((sd / "foamstudio.json").read_text(encoding="utf-8"))
    md["run"]["iterations"] = 17
    (sd / "foamstudio.json").write_text(json.dumps(md), encoding="utf-8")
    # Kurulum dizininde eski (OpenFOAM koşusundan kalma) sonuçlar: çözüm kopyasına taşınmaz, Kurulum'a dokunulmaz
    (sd / "postProcessing" / "p_inlet" / "250").mkdir(parents=True)
    (sd / "250").mkdir()
    # önceki çözüm koşusundan kalanlar da temizlenir
    old = tmp_path / "sol" / "case"
    (old / "postProcessing" / "p_inlet" / "99").mkdir(parents=True)
    (old / "99").mkdir()
    _e2, ctx, r = run_solution(tmp_path, scell, exe)
    assert r.ok, r.message
    assert (exe.parent / "iters_seen.txt").read_text() == "17"
    cd = Path(r.outputs["case_dir"])
    assert not (cd / "postProcessing").exists() and not (cd / "250").exists() and not (cd / "99").exists()
    assert (cd / "0").is_dir() and (sd / "250").is_dir() and (sd / "postProcessing" / "p_inlet" / "250").is_dir()
    assert json.loads((cd / "foamstudio.json").read_text())["iteration_count"] == 17
    assert (cd / "case.foam").is_file() and r.outputs["model"] == str(cd / "foamstudio.json")
    # parametre iterasyonu modele ve vakaya işlenir
    _e3, _c3, r3 = run_solution(tmp_path, scell, exe, params={"iterations": 4}, wd="sol2")
    assert r3.ok and json.loads(Path(r3.outputs["case_file"]).read_text())["control"]["iterations"] == 4
    assert json.loads((Path(r3.outputs["case_dir"]) / "foamstudio.json").read_text())["run"]["iterations"] == 4
    # Düzenle: vakayı FoamStudio kopyasında açar
    seen = {}
    monkeypatch.setattr(solp, "launch_gui", lambda cmd, **kw: seen.update(cmd=list(cmd), **kw))
    ctx.cell.outputs = r.outputs
    ctx.settings.extra["solver_python"] = str(_fake_py(tmp_path))
    OscarPrivateSolutionEngine().edit(ctx)
    assert Path(seen["cmd"][1]) == PRIVATE_GUI / "run_foamstudio.py" and seen["cmd"][2] == str(cd)


def test_f4_results_union_of_postprocessing_and_summary(tmp_path):
    cd = tmp_path / "sol" / "case"
    (cd / "results").mkdir(parents=True)
    model = {"models": {"energy": False}, "materials": [{"name": "air", "density": 2.0}],
             "cell_zones": [{"name": "fluid", "material": "air"}],
             "reports": [{"name": "p_in", "kind": "surface", "operation": "area-weighted-average", "quantity": "p",
                          "surfaces": ["inlet"]},
                         {"name": "mdot_inlet", "kind": "surface", "operation": "mass-flow-rate", "quantity": "p",
                          "surfaces": ["inlet"]}]}
    (cd / "foamstudio.json").write_text(json.dumps(model))
    for fo, val in (("p_in", "5.0"), ("mdot_inlet", "-0.25")):
        d = cd / "postProcessing" / fo / "0"
        d.mkdir(parents=True)
        (d / "surfaceFieldValue.dat").write_text(f"# Time  value\n1  1.0\n2  {val}\n")
    summ = {"status": "converged", "converged": True, "iterations": 2, "residuals": {"p": 1e-6},
            "global": {"inlet_mass_flow": 0.5, "pressure_drop": 12.5}}
    (cd / "results" / "summary.json").write_text(json.dumps(summ))
    sol = make_cell("B2", C.SOLUTION, "oscar_private_solution",
                    outputs={"case_dir": str(cd), "summary": str(cd / "results" / "summary.json"), "metrics": {}})
    rcell = make_cell("B3", C.RESULTS, "oscar_private_results", settings={"derived": {"dp2": "pressure_drop*2"}})
    r = OscarPrivateResultsEngine().update(make_ctx(rcell, tmp_path / "res", inputs=[sol], tool_settings=tsettings()))
    assert r.ok, r.message
    m = r.out_params
    assert m["p_in"] == pytest.approx(10.0) and m["mdot_inlet"] == pytest.approx(0.5)      # FoamStudio kuralı (ρ ile)
    assert m["pressure_drop"] == 12.5 and m["inlet_mass_flow"] == 0.5 and m["res_p"] == 1e-6 and m["dp2"] == 25.0
    assert r.outputs["foam_file"] == str(cd / "case.foam") and r.outputs["solver"] == "oscar_private"
