"""OSCAR Private sonuç VERİ katmanı (İP-7) ve Sonuçlar motorunun görüntüleyici yolları için BAĞIMSIZ testler (D-2).

Qt'siz. Veri, GERÇEK ikiliyle (bilesenler/oscar_private/src/*.cpp, `g++ -std=c++17 -O2 -pthread`; derleyici ya da kaynak
yoksa gerçek-ikili testleri atlanır) küçük vakalardan üretilir ve tablo değerleri summary.json ile BİREBİR karşılaştırılır.
Ek olarak sentetik özetlerle her uyarı kuralı (durum, kütle/ısı dengesi) ve kenar durumlar sınanır. Tüm dosyalar tmp altındadır.
İkili, sistem geçici dizininde (kaynak parmak izine göre) önbelleğe alınır; depo klasörüne hiçbir şey yazılmaz.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, make_cell, make_ctx, settings  # noqa: E402

from workbench.engines import oscar_private_results_data as D  # noqa: E402
from workbench.engines import results_oscar_private as rop  # noqa: E402
from workbench.engines.results_oscar_private import OscarPrivateResultsEngine  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
OP_SRC = REPO / "bilesenler" / "oscar_private" / "src"
C = CellType


# =============================================================================================== gerçek ikili (önbellekli)
def build_real_exe() -> Path:
    """`g++ -std=c++17 -O2 -pthread` ile derle (kaynak parmak izine göre sistem tmp'sinde önbellek). Olmazsa pytest.skip."""
    cxx = shutil.which("g++") or shutil.which("c++")
    srcs = sorted(OP_SRC.glob("*.cpp"))
    if not cxx or not srcs:
        pytest.skip("g++ ya da OSCAR Private kaynakları yok")
    h = hashlib.sha1()
    for f in sorted(OP_SRC.iterdir()):
        st = f.stat()
        h.update(f"{f.name}:{st.st_size}:{int(st.st_mtime)}".encode())
    d = Path(tempfile.gettempdir()) / f"mtagwb_d2_op_{h.hexdigest()[:12]}"
    exe = d / "oscar_private"
    if exe.is_file():
        return exe
    d.mkdir(parents=True, exist_ok=True)
    tmp_out = d / f"build_{os.getpid()}"
    try:
        r = subprocess.run([cxx, "-std=c++17", "-O2", "-o", str(tmp_out), *map(str, srcs), "-pthread"], capture_output=True,
                           text=True, timeout=170)
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"derleme yapılamadı: {exc}")
    if r.returncode != 0 or not tmp_out.is_file():
        pytest.skip("OSCAR Private derlenemedi:\n" + r.stderr[-500:])
    os.replace(tmp_out, exe)
    return exe


@pytest.fixture(scope="session")
def real_exe_d2():
    return build_real_exe()


BOX = {"type": "box", "n": [24, 8, 1], "min": [0, 0, 0], "max": [1.0, 0.1, 0.01],
       "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls", "zmin": "frontBack", "zmax": "frontBack"},
       "types": {"walls": "wall", "frontBack": "empty"}}
ISO_CASE = {"schema": "oscar-private-case/1", "mesh": BOX, "fluid": {"rho": 1.0, "mu": 0.01},
            "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 0.1},
                           "outlet": {"type": "pressure-outlet", "pressure": 0.0}, "walls": {"type": "wall"}},
            "control": {"iterations": 400}, "output": {"dir": "results"}}
HEAT_CASE = {"schema": "oscar-private-case/1", "mesh": dict(BOX, n=[40, 8, 1]), "physics": {"flow": True, "energy": True},
             "fluid": {"rho": 1.0, "mu": 0.01, "cp": 1000, "k": 1.0},
             "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 0.5, "temperature": 300},
                            "outlet": {"type": "pressure-outlet", "pressure": 0, "temperature": 300},
                            "walls": {"type": "wall", "thermal": "temperature", "wall_temperature": 400}},
             "initial": {"velocity": [0.5, 0, 0], "temperature": 300}, "control": {"iterations": 300},
             "output": {"dir": "results"}}


def run_real(exe: Path, root: Path, name: str, case: dict, stop: bool = False) -> Path:
    cd = root / name
    cd.mkdir(parents=True)
    (cd / "case.json").write_text(json.dumps(case), encoding="utf-8")
    if stop:
        (cd / "oscar_private.stop").write_text("stop\n")
    r = subprocess.run([str(exe), "case.json"], cwd=cd, capture_output=True, text=True, timeout=120)
    (cd / "log.oscar_private").write_text(r.stdout, encoding="utf-8")
    return cd / "results"


@pytest.fixture(scope="session")
def runs(real_exe_d2, tmp_path_factory):
    root = tmp_path_factory.mktemp("d2_runs")
    out = {"iso": run_real(real_exe_d2, root, "iso", ISO_CASE), "heat": run_real(real_exe_d2, root, "heat", HEAT_CASE),
           "maxit": run_real(real_exe_d2, root, "maxit", dict(ISO_CASE, control={"iterations": 3})),
           "stopped": run_real(real_exe_d2, root, "stopped", ISO_CASE, stop=True),
           "error": run_real(real_exe_d2, root, "error", dict(ISO_CASE, mesh={"type": "polyMesh", "path": "yok_polyMesh"}))}
    return out


def raw(d: Path) -> dict:
    return json.loads((d / "summary.json").read_text(encoding="utf-8"))


# =============================================================================================== 1) gerçek koşular: durum
def test_real_runs_have_expected_status(runs):
    assert raw(runs["iso"])["status"] == "converged" and raw(runs["heat"])["status"] == "converged"
    assert raw(runs["maxit"])["status"] == "max_iterations" and raw(runs["maxit"])["iterations"] == 3
    assert raw(runs["stopped"])["status"] == "stopped" and raw(runs["stopped"])["iterations"] == 1
    assert raw(runs["error"])["status"] == "error" and raw(runs["error"])["message"]


# =============================================================================================== 2) dosya çözümleme
def test_resolve_files_from_dir_file_and_case_dir(runs):
    res = runs["heat"]
    for given in (res, res / "summary.json", res / "result.vtu", res.parent):             # dizin / dosya / vaka dizini
        rf = D.resolve_files(given)
        assert rf.results_dir == res and rf.summary == res / "summary.json" and rf.residuals_csv == res / "residuals.csv"
        assert rf.result_vtu == res / "result.vtu" and rf.boundary_vtp == res / "boundary.vtp" and rf.any()


def test_resolve_files_for_error_run_has_only_summary(runs):
    rf = D.resolve_files(runs["error"])
    assert rf.summary and not rf.result_vtu and not rf.boundary_vtp and rf.any()


def test_resolve_files_empty_dir_and_nonexistent(tmp_path):
    assert not D.resolve_files(tmp_path).any()
    assert not D.resolve_files(tmp_path / "yok").any()
    with pytest.raises(D.ResultsDataError, match="bulunamadı"):
        D.load_results(tmp_path)


def test_resolve_files_uses_summary_files_names(tmp_path):
    (tmp_path / "summary.json").write_text(json.dumps({"schema": "oscar-private-result/1", "status": "converged",
                                                       "files": {"volume": "alan.vtu", "boundary": "sinir.vtp",
                                                                 "history": "gecmis.csv"}}), encoding="utf-8")
    for n in ("alan.vtu", "sinir.vtp", "gecmis.csv"):
        (tmp_path / n).write_text("x")
    rf = D.resolve_files(tmp_path)
    assert (rf.result_vtu.name, rf.boundary_vtp.name, rf.residuals_csv.name) == ("alan.vtu", "sinir.vtp", "gecmis.csv")
    # standart ad varsa o önceliklidir
    (tmp_path / "result.vtu").write_text("y")
    assert D.resolve_files(tmp_path).result_vtu.name == "result.vtu"


def test_files_from_outputs_keys_and_priority(runs, tmp_path):
    res = runs["heat"]
    for key, val in (("results_dir", res), ("summary", res / "summary.json"), ("result_vtu", res / "result.vtu"),
                     ("residuals_csv", res / "residuals.csv"), ("boundary_vtp", res / "boundary.vtp")):
        rf = D.files_from_outputs({key: str(val)})
        assert rf is not None and rf.summary == res / "summary.json" and rf.result_vtu == res / "result.vtu", key
    log = tmp_path / "x.log"
    log.write_text("log")
    rf = D.files_from_outputs({"results_dir": str(res), "log": str(log)})
    assert rf.log == log
    alt = tmp_path / "baska.vtu"
    alt.write_text("z")
    assert D.files_from_outputs({"results_dir": str(res), "result_vtu": str(alt)}).result_vtu == alt     # açık yol öncelikli
    assert D.files_from_outputs(None) is None and D.files_from_outputs({}) is None
    assert D.files_from_outputs({"results_dir": str(tmp_path / "yok")}) is None
    assert D.files_from_outputs({"metrics": {"a": 1}}) is None


# =============================================================================================== 3) özet: birebir değerler
@pytest.mark.parametrize("name", ["iso", "heat", "maxit", "stopped"])
def test_overview_values_are_exactly_summary_values(runs, name):
    s = raw(runs[name])
    d = D.load_results(runs[name])
    assert d.summary == s                                                           # ham özet değişmeden taşınır
    rows = {r.key: r for _t, rs in d.overview() for r in rs}
    assert rows["status"].raw == s["status"] and rows["iterations"].raw == s["iterations"]
    assert rows["converged"].raw is s["converged"] and rows["converged"].text == ("Evet" if s["converged"] else "Hayır")
    assert rows["status"].text == D.STATUS_TEXT[s["status"]]
    for k, v in s["mesh"].items():
        assert rows[f"mesh.{k}"].raw == v and rows[f"mesh.{k}"].text == D.fmt_num(v)
    for k, v in s["global"].items():
        assert rows[f"global.{k}"].raw == v
        if isinstance(v, float):
            assert rows[f"global.{k}"].exact == repr(v)
    for k, v in s["residuals"].items():
        assert rows[f"residuals.{k}"].raw == v
    assert rows["mesh.cells"].text == str(s["mesh"]["cells"]) and rows["elapsed_s"].raw == s["elapsed_s"]
    titles = [t for t, _ in d.overview()]
    assert titles == ["Durum", "Ağ", "Global büyüklükler", "Son kalıntılar"]


def test_overview_units_and_text_formats_for_heated_run(runs):
    s = raw(runs["heat"])
    rows = {r.key: r for _t, rs in D.load_results(runs["heat"]).overview() for r in rs}
    assert rows["mesh.volume"].unit == "m³" and rows["global.pressure_drop"].unit == "Pa"
    assert rows["global.inlet_mass_flow"].unit == "kg/s" and rows["global.heat_imbalance"].unit == "W"
    assert rows["global.pressure_drop"].text == f"{s['global']['pressure_drop']:.6g}"            # 6 anlamlı basamak
    assert rows["global.pressure_drop"].exact == repr(s["global"]["pressure_drop"])             # tooltip tam değer
    assert rows["energy"].text == "Evet" and rows["turbulence"].text == "laminar"
    assert rows["elapsed_s"].text.endswith(" s")


def test_error_run_overview_is_single_status_section(runs):
    s = raw(runs["error"])
    d = D.load_results(runs["error"])
    assert d.overview() == D.overview_sections(s)
    (title, rows), = d.overview()
    assert title == "Durum" and [r.key for r in rows] == ["status", "message"]
    assert rows[1].text == s["message"] and rows[0].text == "Hata"
    assert d.patches().rows == [] and d.volume_fields() == [] and d.boundary_fields() == []


@pytest.mark.parametrize("name", ["iso", "heat", "maxit", "stopped"])
def test_patch_table_cells_match_summary_exactly(runs, name):
    s = raw(runs[name])
    pt = D.load_results(runs[name]).patches()
    assert [r["name"] for r in pt.rows] == [p["name"] for p in s["patches"]]
    assert pt.rows == s["patches"]                                                  # satırlar özetteki nesnelerin kendisi
    for r, p in enumerate(s["patches"]):
        for c, (key, _t, _u) in enumerate(pt.columns):
            assert pt.raw(r, c) == p.get(key)
            if key in p and isinstance(p[key], (int, float)) and not isinstance(p[key], bool):
                assert pt.text(r, c) == D.fmt_num(p[key])
                if isinstance(p[key], float):
                    assert float(pt.exact(r, c)) == p[key]                           # tooltip kayıpsız
            if key not in p:
                assert pt.text(r, c) == "—" and pt.exact(r, c) == ""
    keys = [c[0] for c in pt.columns]
    assert keys[:2] == ["name", "type"]
    assert ("T_avg_mass" in keys) is (name == "heat") and ("heat_rate" in keys) is (name == "heat")
    assert [c for c in keys if c not in {k for k, _t, _u in D.PATCH_COLUMNS}] == []


def test_patch_table_vector_and_headers(runs):
    pt = D.load_results(runs["heat"]).patches()
    ci = [c[0] for c in pt.columns].index("U_avg")
    r = [p["name"] for p in pt.rows].index("inlet")
    assert pt.text(r, ci) == "(0.5, 0, 0)" and pt.exact(r, ci).startswith("[0.5")
    assert pt.header([c[0] for c in pt.columns].index("area")) == "Alan [m²]" and pt.header(0) == "Yama"


def test_patch_table_synthetic_missing_and_nonfinite():
    s = {"patches": [{"name": "a", "type": "wall", "area": 1.0, "mass_flow": float("nan")}, {"name": "b", "type": "empty"},
                     "bozuk", {"name": "c", "area": 2.5e-9, "yplus_max": 31.2345678}]}
    pt = D.patch_table(s)
    assert [r["name"] for r in pt.rows] == ["a", "b", "c"]                          # sözlük olmayan atlanır
    cols = [c[0] for c in pt.columns]
    assert cols == ["name", "type", "area", "mass_flow", "yplus_max"]
    assert pt.text(0, cols.index("mass_flow")) == "—"                              # NaN -> —
    assert pt.text(1, cols.index("area")) == "—" and pt.text(2, cols.index("area")) == "2.5e-09"
    assert pt.text(2, cols.index("yplus_max")) == "31.2346"
    assert D.patch_table({}).rows == [] and D.patch_table({}).columns == []


# =============================================================================================== 4) summary yükleme hataları
def test_load_summary_errors(tmp_path):
    with pytest.raises(D.ResultsDataError, match="summary.json yok"):
        D.load_summary(tmp_path / "summary.json")
    p = tmp_path / "summary.json"
    p.write_text("{yarım", encoding="utf-8")
    with pytest.raises(D.ResultsDataError, match="okunamadı"):
        D.load_summary(p)
    p.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(D.ResultsDataError, match="beklenen biçimde değil"):
        D.load_summary(p)
    p.write_text(json.dumps({"schema": "baska/1"}), encoding="utf-8")
    with pytest.raises(D.ResultsDataError, match="şeması tanınmadı"):
        D.load_summary(p)
    p.write_text(json.dumps({"schema": "oscar-private-result/2", "status": "converged"}), encoding="utf-8")
    assert D.load_summary(p)["status"] == "converged"                                  # ileri sürüm kabul
    p.write_bytes(b"\xef\xbb\xbf" + json.dumps({"status": "stopped"}).encode())        # BOM'lu, şemasız
    assert D.load_summary(p)["status"] == "stopped"


def test_load_results_collects_unreadable_files_in_errors(runs, tmp_path):
    dst = tmp_path / "res"
    shutil.copytree(runs["heat"], dst)
    (dst / "summary.json").write_text("{bozuk", encoding="utf-8")
    d = D.load_results(dst)
    assert d.summary is None and d.residuals and len(d.errors) == 1 and "summary.json okunamadı" in d.errors[0]
    assert [n.level for n in d.notices()] == ["error"] and d.overview() == [] and d.patches().rows == []
    (dst / "residuals.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    d2 = D.load_results(dst)
    assert len(d2.errors) == 2 and d2.residuals is None


def test_results_data_title(runs, tmp_path):
    assert D.load_results(runs["heat"]).title == "heat"                                 # 'results' adı -> vaka klasörü adı
    other = tmp_path / "ozel"
    other.mkdir()
    (other / "summary.json").write_text(json.dumps({"status": "converged"}), encoding="utf-8")
    assert D.load_results(other).title == "ozel"


# =============================================================================================== 5) kalıntılar
@pytest.mark.parametrize("name", ["iso", "heat", "maxit"])
def test_residuals_csv_consistent_with_summary(runs, name):
    s = raw(runs[name])
    res = D.load_results(runs[name]).residuals
    assert res and res.iterations == list(range(1, s["iterations"] + 1))
    assert len(res.pit) == len(res.iterations) and all(isinstance(x, int) for x in res.pit) and "pIt" not in res.series
    assert all(len(v) == len(res.iterations) for v in res.series.values())
    # CSV 5 anlamlı basamak: son satır summary'deki kalıntılarla uyuşur (cont <-> continuity)
    sm = dict(s["residuals"])
    sm["cont"] = sm.pop("continuity")
    for k, v in res.series.items():
        assert res.series[k][-1] == pytest.approx(sm[k], rel=2e-3, abs=1e-12), k


def test_residuals_series_names_follow_csv_header(runs):
    assert list(D.load_results(runs["heat"]).residuals.series) == ["Ux", "Uy", "p", "cont", "T"]
    assert list(D.load_results(runs["iso"]).residuals.series) == ["Ux", "Uy", "p", "cont"]


def test_load_residuals_robustness(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text("iteration,Ux,p,pIt\n1,1.0e+00,2.0e+00,3\n2,5.0e-01,1.0e+00,3\n3,2.5e-01\n4,", encoding="utf-8")   # yarım satırlar
    r = D.load_residuals(p)
    assert r.iterations == [1, 2] and r.series == {"Ux": [1.0, 0.5], "p": [2.0, 1.0]} and r.pit == [3, 3] and bool(r)
    p.write_text("iteration,Ux\n1,abc\n2,0.5\n", encoding="utf-8")
    assert D.load_residuals(p).iterations == [2]                                       # sayı olmayan satır atlanır
    p.write_text("it,Ux\n1,2\n", encoding="utf-8")
    with pytest.raises(D.ResultsDataError, match="başlığı tanınmadı"):
        D.load_residuals(p)
    p.write_text("", encoding="utf-8")
    with pytest.raises(D.ResultsDataError):
        D.load_residuals(p)
    with pytest.raises(D.ResultsDataError, match="okunamadı"):
        D.load_residuals(tmp_path / "yok.csv")
    p.write_text("iteration,Ux\n", encoding="utf-8")
    assert not D.load_residuals(p)                                                      # yalnız başlık: boş


def test_log_series_drops_nonpositive_and_nonfinite():
    r = D.Residuals(iterations=[1, 2, 3, 4, 5], series={"a": [1.0, 0.0, -1.0, float("nan"), 1e-3], "b": [0.0, 0.0, 0.0, 0.0, 0.0],
                                                         "c": [float("inf"), 2.0, 1.0, 0.5, 0.25]})
    ls = D.log_series(r)
    assert ls["a"] == ([1, 5], [1.0, 1e-3]) and "b" not in ls and ls["c"] == ([2, 3, 4, 5], [2.0, 1.0, 0.5, 0.25])
    assert D.log_series(D.Residuals()) == {}


# =============================================================================================== 6) VTK başlıkları
def test_list_vtk_arrays_on_real_files(runs):
    vol = D.list_vtk_arrays(runs["heat"] / "result.vtu")
    got = {(a.name, a.location): a.ncomp for a in vol}
    for name, nc in (("p", 1), ("U", 3), ("T", 1)):
        assert got[(name, "point")] == nc
    for name, nc in (("p", 1), ("U", 3), ("magU", 1), ("T", 1), ("cellVolume", 1), ("massImbalance", 1)):
        assert got[(name, "cell")] == nc
    assert not any(a.name in ("Points", "connectivity", "offsets", "types", "faces") for a in vol)
    bnd = D.list_vtk_arrays(runs["heat"] / "boundary.vtp")
    assert {a.name for a in bnd} >= {"p", "U", "wallShearStress", "T", "wallHeatFlux", "patchId"}
    assert {a.location for a in bnd} == {"cell"}
    iso = {a.name for a in D.list_vtk_arrays(runs["iso"] / "result.vtu")}
    assert "T" not in iso and "p" in iso                                                   # enerji kapalı: T dizisi yok


def test_field_choices_order_labels_and_location(runs):
    d = D.load_results(runs["heat"])
    vol = d.volume_fields()
    assert [c.name for c in vol] == ["p", "U", "magU", "T", "cellVolume", "massImbalance"]    # sözleşme sırası
    byn = {c.name: c for c in vol}
    assert byn["p"].location == "point" and byn["p"].label == "Basınç p" and byn["p"].unit == "Pa" and byn["U"].ncomp == 3
    assert byn["magU"].location == "cell" and byn["T"].unit == "K"
    bnd = d.boundary_fields()
    assert [c.name for c in bnd][:2] == ["p", "U"] and {c.location for c in bnd} == {"cell"}
    assert [c.name for c in bnd][-1] == "patchId"                                            # sözleşme sırası: yPlus öncesi/sonrası
    extra = D.field_choices([D.VtkArray("zeta", 1, "cell"), D.VtkArray("p", 1, "cell"), D.VtkArray("p", 1, "point")], "volume")
    assert [(c.name, c.location) for c in extra] == [("p", "point"), ("zeta", "cell")]      # bilinmeyen diziler sona


def test_list_vtk_arrays_synthetic_appended_data_and_errors(tmp_path):
    body = (b'<?xml version="1.0"?>\n<VTKFile type="UnstructuredGrid"><UnstructuredGrid><Piece>\n'
            b'<PointData><DataArray type="Float64" Name="p" format="appended" offset="0"/></PointData>\n'
            b'<CellData><DataArray type="Float64" Name="U" NumberOfComponents="3" format="appended" offset="8"/></CellData>\n'
            b'</Piece></UnstructuredGrid>\n<AppendedData encoding="raw">\n_\x00\x01<\x02>&\xff\xfe</AppendedData></VTKFile>')
    f = tmp_path / "a.vtu"
    f.write_bytes(body)
    got = D.list_vtk_arrays(f)
    assert [(a.name, a.ncomp, a.location) for a in got] == [("p", 1, "point"), ("U", 3, "cell")]
    f.write_bytes(b"<VTKFile><PointData><DataArray Name='p'")
    with pytest.raises(D.ResultsDataError, match="çözümlenemedi"):
        D.list_vtk_arrays(f)
    with pytest.raises(D.ResultsDataError, match="okunamadı"):
        D.list_vtk_arrays(tmp_path / "yok.vtu")


# =============================================================================================== 7) uyarı kuralları
def N(s: dict, **kw):
    return [(n.level, n.text) for n in D.notices(s, **kw)]


def test_notices_error_status_only_error():
    out = D.notices({"status": "error", "message": "ağ okunamadı", "global": {"mass_imbalance_rel": 5.0}})
    assert [(n.level, n.text) for n in out] == [("error", "Çözüm hata ile bitti: ağ okunamadı")]


def test_notices_status_rules():
    out = N({"status": "max_iterations", "iterations": 500})
    assert out == [("warning", "Çözüm 500 iterasyonda yakınsamadı (iterasyon sınırı).")]
    out = N({"status": "stopped", "iterations": 17})
    assert out == [("info", "Çözüm kullanıcı isteğiyle 17. iterasyonda durduruldu.")]
    assert N({"status": "converged", "iterations": 9}) == []
    assert N({}) == []


@pytest.mark.parametrize("rel,warn", [(1e-3, False), (1.0001e-3, True), (2e-3, True), (-2e-3, True), (-1e-3, False), (1e-9, False)])
def test_notices_mass_imbalance_relative_threshold(rel, warn):
    out = N({"status": "converged", "global": {"mass_imbalance_rel": rel, "mass_imbalance": 1e-6}})
    assert bool(out) is warn
    if warn:
        assert out[0][0] == "warning" and "Kütle dengesi bozuk" in out[0][1] and "> 0.001" in out[0][1]


def test_notices_mass_imbalance_absolute_is_normalised_by_inlet_flow():
    base = {"status": "converged"}
    assert N(dict(base, **{"global": {"mass_imbalance": 0.0005, "inlet_mass_flow": 1.0}})) == []        # bağıl 5e-4 < 1e-3
    assert len(N(dict(base, **{"global": {"mass_imbalance": 0.002, "inlet_mass_flow": 1.0}}))) == 1      # bağıl 2e-3
    assert N(dict(base, **{"global": {"mass_imbalance": 0.002, "inlet_mass_flow": 100.0}})) == []        # 2e-5: büyük debide sorun yok
    assert len(N(dict(base, **{"global": {"mass_imbalance": 0.002, "inlet_mass_flow": 0.0}}))) == 1      # giriş yok: mutlak değer
    assert len(N(dict(base, **{"global": {"mass_imbalance": -0.002, "inlet_mass_flow": -1.0}}))) == 1   # işaret önemsiz
    assert N(dict(base, **{"global": {"mass_imbalance": 1e-6}})) == []


def test_notices_mass_threshold_is_configurable():
    s = {"status": "converged", "global": {"mass_imbalance_rel": 5e-3}}
    assert N(s, mass_tol=1e-2) == [] and len(N(s, mass_tol=1e-3)) == 1


@pytest.mark.parametrize("imb,warn", [(0.0, False), (0.99, False), (1.01, True), (-2.0, True)])
def test_notices_heat_imbalance_relative_to_patch_heat(imb, warn):
    s = {"status": "converged", "global": {"heat_imbalance": imb},
         "patches": [{"name": "a", "heat_rate": 60.0}, {"name": "b", "heat_rate": -40.0}]}        # ölçek = 100 W; eşik %1
    out = N(s)
    assert bool(out) is warn
    if warn:
        assert out[0][0] == "warning" and "Isı dengesi bozuk" in out[0][1]


def test_notices_heat_scale_uses_source_total_and_zero_scale():
    big = {"status": "converged", "global": {"heat_imbalance": 5.0, "heat_source_total": 1000.0}, "patches": []}
    assert N(big) == []                                                                       # 5/1000 < 1e-2
    absolute = {"status": "converged", "global": {"heat_imbalance": 0.5}, "patches": []}      # ölçek yok: mutlak
    assert len(N(absolute)) == 1
    assert N({"status": "converged", "global": {"heat_imbalance": 0.001}}) == []
    assert len(N({"status": "converged", "global": {"heat_imbalance": 5.0}, "patches": [{"name": "a", "heat_rate": 100.0}]},
                 heat_tol=1e-2)) == 1
    assert N({"status": "converged", "global": {"heat_imbalance": 5.0}, "patches": [{"name": "a", "heat_rate": 100.0}]},
             heat_tol=0.1) == []


def test_notices_solver_warnings_become_info_and_order():
    s = {"status": "max_iterations", "iterations": 3, "global": {"mass_imbalance_rel": 0.5}, "warnings": ["w1", "w2"]}
    out = N(s)
    assert [l for l, _ in out] == ["warning", "warning", "info", "info"]
    assert out[2][1] == "Çözücü uyarısı: w1" and "Kütle dengesi" in out[1][1]


@pytest.mark.parametrize("name,levels_", [("iso", []), ("heat", []), ("maxit", ["warning", "info", "info"]), ("stopped", None),
                                          ("error", ["error"])])
def test_real_run_notices(runs, name, levels_):
    d = D.load_results(runs[name])
    ns = d.notices()
    if name == "stopped":
        assert ns[0].level == "info" and "durduruldu" in ns[0].text
    elif name == "maxit":
        assert ns[0].level == "warning" and "3 iterasyonda yakınsamadı" in ns[0].text
        assert all(n.level == "info" and n.text.startswith("Çözücü uyarısı") for n in ns[1:])
    elif name == "error":
        assert [n.level for n in ns] == ["error"] and raw(runs["error"])["message"] in ns[0].text
    else:
        assert [n.level for n in ns] == levels_, [n.text for n in ns]
    if name in ("iso", "heat"):                                                                # gerçek denge eşik altı
        g = raw(runs[name])["global"]
        assert abs(g["mass_imbalance_rel"]) < D.MASS_IMBALANCE_TOL


# =============================================================================================== 8) biçimlendirme
@pytest.mark.parametrize("v,expect", [(None, "—"), (True, "Evet"), (False, "Hayır"), ("x", "x"), (3, "3"), (3.0, "3"),
                                      (1234567.0, "1234567"), (1e12, "1e+12"), (0.000123456789, "0.000123457"),
                                      (float("nan"), "—"), (float("inf"), "—"), (-2.5, "-2.5"), (1 / 3, "0.333333"),
                                      ([1], "[1]")])
def test_fmt_num(v, expect):
    assert D.fmt_num(v) == expect


def test_fmt_num_digits_vec_exact_duration():
    assert D.fmt_num(math.pi, 3) == "3.14" and D.fmt_vec([1, 0.123456789, -2]) == "(1, 0.1235, -2)" and D.fmt_vec(5) == "5"
    assert D.exact_text(0.1) == "0.1" and D.exact_text([0.5, 2]) == "[0.5, 2]" and D.exact_text("a") == "a"
    assert D.fmt_duration(0.04) == "0.04 s" and D.fmt_duration(59.9) == "59.9 s" and D.fmt_duration(61) == "1 dk 01 s"
    assert D.fmt_duration(3725) == "1 sa 02 dk 05 s" and D.fmt_duration(None) == "—" and D.fmt_duration(float("inf")) == "—"
    assert D.fmt_duration("abc") == "—"


# =============================================================================================== 9) rapor PNG
def test_report_lines_contain_summary_and_notices(runs):
    d = D.load_results(runs["maxit"])
    lines = D.report_lines(d)
    assert lines[0] == "Durum:" and any(l.strip().startswith("İterasyon: 3") for l in lines)
    assert any(l.startswith("! Çözüm 3 iterasyonda") for l in lines)
    syn = D.ResultsData(D.ResultFiles(Path("x")), summary={"status": "stopped", "iterations": 4, "warnings": ["uyarı1"]})
    assert [l for l in D.report_lines(syn) if l[:2] in ("! ", "i ")] == ["i Çözüm kullanıcı isteğiyle 4. iterasyonda durduruldu.",
                                                                         "i Çözücü uyarısı: uyarı1"]


def test_report_png_requires_matplotlib_or_writes_png(runs, tmp_path, monkeypatch):
    d = D.load_results(runs["heat"])
    try:
        import matplotlib  # noqa: F401
        has_mpl = True
    except ImportError:
        has_mpl = False
    if has_mpl:
        out = D.save_report_png(d, tmp_path / "alt" / "rapor.png", "Başlık")
        data = out.read_bytes()
        assert out == tmp_path / "alt" / "rapor.png" and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 20_000
    # matplotlib yokmuş gibi (her iki ortamda): ReportUnavailable
    for mod in ("matplotlib", "matplotlib.figure", "matplotlib.backends.backend_agg"):
        monkeypatch.setitem(sys.modules, mod, None)
    with pytest.raises(D.ReportUnavailable, match="matplotlib"):
        D.save_report_png(d, tmp_path / "x.png")
    with pytest.raises(D.ReportUnavailable):
        D.build_report_figure(d)
    assert not (tmp_path / "x.png").exists()


# =============================================================================================== 10) motor: sonuçları aç (viewer yolları)
def sol_cell_from(res: Path, with_log=True, **extra):
    o = {"case_dir": str(res.parent), "results_dir": str(res), "summary": str(res / "summary.json"),
         "result_vtu": str(res / "result.vtu"), "boundary_vtp": str(res / "boundary.vtp"),
         "residuals_csv": str(res / "residuals.csv")}
    if with_log:
        o["log"] = str(res.parent / "log.oscar_private")
    o.update(extra)
    return make_cell("A4", C.SOLUTION, "oscar_private_solution", outputs=o)


def results_ctx(tmp: Path, sol, cell_settings=None, cell_outputs=None, **tool):
    cell = make_cell("A5", C.RESULTS, "oscar_private_results", settings=cell_settings or {}, outputs=cell_outputs or {})
    return make_ctx(cell, tmp / "res", inputs=[sol] if sol is not None else [], tool_settings=settings(extra=tool))


def fake_pv(tmp: Path) -> Path:
    p = tmp / "paraview_fake" / "paraview.exe"
    p.parent.mkdir(parents=True)
    p.write_text("x")
    return p


def test_results_dir_prefers_cell_outputs_then_upstream(runs, tmp_path):
    eng = OscarPrivateResultsEngine()
    sol = sol_cell_from(runs["heat"])
    assert eng.results_dir(results_ctx(tmp_path, sol)) == runs["heat"]
    other = tmp_path / "baska"
    other.mkdir()
    ctx = results_ctx(tmp_path, sol, cell_outputs={"results_dir": str(other)})
    assert eng.results_dir(ctx) == other                                                   # hücrenin kendi çıktısı önce
    ctx = results_ctx(tmp_path, sol, cell_outputs={"results_dir": str(tmp_path / "yok")})
    assert eng.results_dir(ctx) == runs["heat"]                                           # yoksa yukarı akış
    only_summary = make_cell("A4", C.SOLUTION, "oscar_private_solution", outputs={"case_dir": str(runs["iso"].parent),
                                                                                                 "summary": str(runs["iso"] / "summary.json")})
    assert eng.results_dir(results_ctx(tmp_path, only_summary)) == runs["iso"]            # summary -> üst dizin
    assert eng.results_dir(results_ctx(tmp_path, None)) is None
    assert eng.results_dir(results_ctx(tmp_path, make_cell("A4", C.SOLUTION, "oscar_private_solution"))) is None


def test_viewer_command_builtin_window(runs, tmp_path):
    eng = OscarPrivateResultsEngine()
    sol = sol_cell_from(runs["heat"])
    cmd = eng.viewer_command(results_ctx(tmp_path, sol))
    assert cmd[1:4] == ["-m", "workbench.ui.oscar_private_results", "--results"] and cmd[4] == str(runs["heat"])
    assert cmd[cmd.index("--log") + 1] == str(runs["heat"].parent / "log.oscar_private") and "--paraview" not in cmd
    pv = fake_pv(tmp_path)
    cmd = eng.viewer_command(results_ctx(tmp_path, sol, paraview_exe=str(pv)))
    assert cmd[cmd.index("--paraview") + 1] == str(pv)
    cmd = eng.viewer_command(results_ctx(tmp_path, sol_cell_from(runs["heat"], with_log=False)))
    assert "--log" not in cmd
    assert eng.viewer_command(results_ctx(tmp_path, None)) is None


def test_viewer_command_paraview_branch(runs, tmp_path):
    eng = OscarPrivateResultsEngine()
    sol = sol_cell_from(runs["heat"])
    pv = fake_pv(tmp_path)
    ctx = results_ctx(tmp_path, sol, cell_settings={"viewer": "paraview"}, paraview_exe=str(pv))
    assert eng.viewer_command(ctx) == [str(pv), str(runs["heat"] / "result.vtu")]
    assert eng.viewer_command(results_ctx(tmp_path, sol, cell_settings={"viewer": "paraview"})) is None        # ParaView yok
    nov = sol_cell_from(runs["error"])                                                    # VTU yok (hata koşusu)
    assert eng.viewer_command(results_ctx(tmp_path, nov, cell_settings={"viewer": "paraview"}, paraview_exe=str(pv))) is None
    ctx2 = results_ctx(tmp_path, None, cell_settings={"viewer": "paraview"}, paraview_exe=str(pv))
    assert eng.viewer_command(ctx2) is None


def test_open_results_launches_builtin_window_in_separate_process(runs, tmp_path, monkeypatch):
    eng = OscarPrivateResultsEngine()
    calls = []
    monkeypatch.setattr(rop, "launch_gui", lambda cmd, **kw: calls.append((list(cmd), kw)))
    monkeypatch.setattr(rop, "open_with_system", lambda p: pytest.fail("sistem uygulaması çağrılmamalı"))
    monkeypatch.delattr(sys, "frozen", raising=False)
    ctx = results_ctx(tmp_path, sol_cell_from(runs["heat"]))
    assert eng.open_results(ctx) is None
    (cmd, kw), = calls
    assert "workbench.ui.oscar_private_results" in cmd and kw["env"]["QT_API"] == "pyside6"
    assert str(REPO) in kw["env"]["PYTHONPATH"].split(os.pathsep) and Path(kw["cwd"]) == REPO
    assert any(l.startswith("> ") for l in ctx.lines)


def test_open_results_paraview_and_system_fallbacks(runs, tmp_path, monkeypatch):
    eng = OscarPrivateResultsEngine()
    launched, opened = [], []
    monkeypatch.setattr(rop, "launch_gui", lambda cmd, **kw: launched.append(list(cmd)))
    monkeypatch.setattr(rop, "open_with_system", lambda p: opened.append(p))
    sol = sol_cell_from(runs["heat"])
    pv = fake_pv(tmp_path)
    vtu = str(runs["heat"] / "result.vtu")
    eng.open_results(results_ctx(tmp_path, sol, cell_settings={"viewer": "paraview"}, paraview_exe=str(pv)))
    assert launched == [[str(pv), vtu]] and not opened
    launched.clear()
    ctx = results_ctx(tmp_path, sol, cell_settings={"viewer": "paraview"})                 # ParaView yok -> sistem
    eng.open_results(ctx)
    assert not launched and opened == [vtu] and any("ParaView bulunamadı" in l for l in ctx.lines)
    opened.clear()
    monkeypatch.setattr(sys, "frozen", True, raising=False)                                # donmuş uygulama: python -m yok
    ctx = results_ctx(tmp_path, sol)
    eng.open_results(ctx)
    assert not launched and opened == [vtu] and any("donmuş uygulamada yok" in l for l in ctx.lines)
    opened.clear()
    eng.open_results(results_ctx(tmp_path, sol, paraview_exe=str(pv)))                      # donmuş: viewer=paraview istenmedi
    assert not launched and opened == [vtu]
    monkeypatch.delattr(sys, "frozen", raising=False)


def test_open_results_without_files_only_logs(runs, tmp_path, monkeypatch):
    eng = OscarPrivateResultsEngine()
    monkeypatch.setattr(rop, "launch_gui", lambda *a, **k: pytest.fail("başlatılmamalı"))
    monkeypatch.setattr(rop, "open_with_system", lambda p: pytest.fail("açılmamalı"))
    ctx = results_ctx(tmp_path, None)
    assert eng.open_results(ctx) is None and any("Sonuç dizini yok" in l for l in ctx.lines)
    nov = sol_cell_from(runs["error"])                                                      # dizin var ama VTU yok
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    ctx = results_ctx(tmp_path, nov)
    assert eng.open_results(ctx) is None and any("result.vtu" in l for l in ctx.lines)
    monkeypatch.delattr(sys, "frozen", raising=False)


# =============================================================================================== 11) gerçek ikili zincir: Çözüm çıktıları -> veri katmanı
def test_solution_engine_outputs_feed_data_layer_and_match_metrics(real_exe_d2, tmp_path, monkeypatch):
    from test_engines_oscar_private import OscarPrivateSetupEngine, OscarPrivateSolutionEngine, REAL_CASE, box_mesh, tsettings
    monkeypatch.setenv("MTAGWB_OSCAR_PRIVATE_EXE", str(real_exe_d2))
    st = tsettings()
    mesh = box_mesh(tmp_path, real_exe_d2)
    scell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": REAL_CASE})
    sres = OscarPrivateSetupEngine().update(make_ctx(scell, tmp_path / "stp", inputs=[mesh], tool_settings=st))
    assert sres.ok, sres.message
    scell.outputs = sres.outputs
    solc = make_cell("A4", C.SOLUTION, "oscar_private_solution")
    r = OscarPrivateSolutionEngine().update(make_ctx(solc, tmp_path / "sol", inputs=[scell], tool_settings=st))
    assert r.ok, r.message
    rf = D.files_from_outputs(r.outputs)
    assert rf is not None and rf.summary and rf.residuals_csv and rf.result_vtu and rf.boundary_vtp and rf.log
    d = D.load_results(rf)
    s = json.loads(Path(r.outputs["summary"]).read_text(encoding="utf-8"))
    assert d.summary == s and not d.errors
    m = r.out_params
    rows = {x.key: x for _t, rs in d.overview() for x in rs}
    assert rows["global.pressure_drop"].raw == m["pressure_drop"] and rows["iterations"].raw == m["iterations_done"]
    assert rows["mesh.cells"].raw == m["cells"] == 192
    pt = d.patches()
    names = [p["name"] for p in pt.rows]
    assert names == ["inlet", "outlet", "walls", "frontBack"]
    ci = [c[0] for c in pt.columns].index("mass_flow")
    assert pt.raw(0, ci) == m["inlet.mass_flow"] and pt.raw(1, ci) == m["outlet.mass_flow"]
    assert d.residuals.iterations[-1] == s["iterations"]
    # Sonuçlar hücresi (Private) aynı çözümü açabilir
    solc.outputs = r.outputs
    ctx = results_ctx(tmp_path, solc)
    assert OscarPrivateResultsEngine().results_dir(ctx) == Path(r.outputs["results_dir"])
    assert D.files_from_outputs({"results_dir": r.outputs["results_dir"]}).result_vtu == Path(r.outputs["result_vtu"])
