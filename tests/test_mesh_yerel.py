"""Ağ hücresi: yerel yeniden ağlama (pmyerel) bütünleşmesi.

Sahte polyMesher + sahte `pmyerel.yerel_ag` ile motor akışı (ayar kapalıyken değişmeyen cfg / akış, açıkken çağrı
argümanları ve çıktının benimsenmesi, geri dönüş yolları, durum dizininin güncellemeler arasında kalması) ve `PM_BIN`
verilmişse gerçek polyMesher ile uçtan uca koşu (tam -> bolgeli_ilk -> yerel).
"""
import json
import os
import shutil
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, ROOT, make_cell, make_ctx, settings, write_exe  # noqa: E402

from workbench.engines import mesh_polymesher as mp  # noqa: E402
from workbench.engines.foamtools import read_counts, write_minimal_polymesh  # noqa: E402
from workbench.engines.mesh_polymesher import PolyMesherEngine  # noqa: E402

PMDIR = ROOT / "bilesenler" / "polymesher"
FT = repr(str(ROOT / "workbench" / "engines" / "foamtools.py"))

# sahte polyMesher: --list + tek parça ağ (tests/test_engines_mesher.py'deki ile aynı davranış)
POLY = '''
import json, sys, pathlib, importlib.util, re
here = pathlib.Path(__file__).resolve().parent
a = sys.argv[1:]
(here / "calls.jsonl").open("a").write(json.dumps({"argv": a, "cwd": str(pathlib.Path.cwd())}) + "\\n")
spec = importlib.util.spec_from_file_location("ft", FT)
ft = importlib.util.module_from_spec(spec); spec.loader.exec_module(ft)
FACES = ["BBOX 0 0 0 50 50 100", "VOLUME 1 196350.0", "FACE 1 plane 1963 0 0 0 Inlet", "FACE 2 plane 1963 0 0 100 Outlet",
         "FACE 3 cylinder 15700 0 0 50 Wall", "FACE 4 plane 10 0 0 0", "FACE 5 plane 10 0 0 0 Outlet.1"]
if a and a[0] == "--version":
    sys.exit(2)
if a and a[0] in ("--list", "--tessellate"):
    print("\\n".join(FACES))
    sys.exit(0)
cfg = pathlib.Path(a[0]).read_text()
(here / "last.cfg").write_text(cfg)
patches = [("walls", "wall", 5)]
for m in re.finditer(r"^patch (\\w+) type (\\w+) (faces|label) (.*)$", cfg, re.M):
    patches.insert(0, (m.group(1), "patch" if m.group(2) in ("inlet", "outlet") else m.group(2), len(m.group(4).split())))
out = re.search(r"^output openfoam (\\S+)", cfg, re.M).group(1)
ft.write_minimal_polymesh(pathlib.Path(out), patches, 6200)
f = re.search(r"^output fluent (\\S+)", cfg, re.M)
if f:
    pathlib.Path(f.group(1)).write_text("(0 fake)")
print("[POLYQ] metric=orthogonal_quality yon=high min=0.215 esik=0.1 esik_alti=0")
print("points 5000 faces 20000 (internal 18000) cells 6200"); print("non-orthogonality max 55.25 avg 12.5")
print("skewness max 1.75"); print("RESULT: mesh valid, all quality limits met")
'''.replace("FT", FT)
YENI_KIPLER = "\n# kipler: --faces-json --split\n"      # exe_supports_yerel ikilide bu işaretleri arar


def mesher_dir(tmp_path, yeni=True, ad="mesher"):
    d = tmp_path / ad
    d.mkdir()
    write_exe(d / "polyMesher", POLY + (YENI_KIPLER if yeni else ""))
    return d


def geometry_cell(tmp_path):
    step = tmp_path / "up" / "geometry.step"
    step.parent.mkdir(exist_ok=True)
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n")
    return make_cell("A2", CellType.GEOMETRY, outputs={
        "step": str(step), "named_selections": [{"name": "Inlet", "kind": "face", "status": "Ok"},
                                                 {"name": "Outlet", "kind": "face", "status": "Ok"},
                                                 {"name": "Wall", "kind": "face", "status": "Ok"}]})


def calls(d):
    p = d / "calls.jsonl"
    c = [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []
    return [x for x in c if x["argv"] != ["--version"]]                          # sürüm sorgusu (önbellekli) sayılmaz


def mesh_ctx(tmp_path, md, st=None, wd="A3"):
    cell = make_cell("A3", CellType.MESH, settings=st or {})
    return make_ctx(cell, tmp_path / wd, inputs=[geometry_cell(tmp_path)], tool_settings=settings(mesher_dir=str(md)))


class SahtePmyerel:
    """`pmyerel` yerine: çağrıları kaydeder, birleşik ağı pmyerel gibi yerinde yazar."""

    def __init__(self, kipler=("tam", "bolgeli_ilk", "yerel"), durum="tamam", hata=None):
        self.kipler, self.durum, self.hata = list(kipler), durum, hata
        self.cagri = []

    def yerel_ag(self, exe, cfg, durum, **kw):
        cfg, durum = Path(cfg), Path(durum)
        self.cagri.append({"exe": str(exe), "cfg": cfg, "durum": durum, "kw": kw, "cfg_metni": cfg.read_text(encoding="utf-8"),
                           "omp": os.environ.get("OMP_NUM_THREADS"), "path": os.environ.get("PATH", "")})
        if self.hata:
            raise self.hata
        kip = self.kipler[min(len(self.cagri) - 1, len(self.kipler) - 1)]
        if self.durum != "tamam":
            return {"durum": self.durum, "kip": kip, "yerel": "hayir", "neden": ["tek parça ağ: polyMesher başarısız (çıkış 1)"],
                    "uyarilar": [], "ozet": f"durum={self.durum}"}
        durum.mkdir(parents=True, exist_ok=True)
        (durum / "durum.json").write_text(json.dumps({"n": len(self.cagri)}))
        vaka = cfg.parent / "foamCase"
        pm, eski = vaka / "constant" / "polyMesh", vaka / "constant" / "polyMesh.onceki"
        onceki = None
        if kip != "ayni":
            kw["gunluk"](f"kip: {kip}")
            kw["gunluk"]("polyMesher: bölge b2 (tasarım bölgesi) ...")
            g = durum / "bolgeler" / "b2" / "gunluk.txt"
            g.parent.mkdir(parents=True, exist_ok=True)
            g.write_text("[POLYQ] metric=orthogonal_quality yon=high min=0.3 esik=0.1 esik_alti=0\n"
                         "points 10 faces 20 (internal 5) cells 2136\nnon-orthogonality max 50.5 avg 9\nskewness max 1.1\n"
                         "RESULT: mesh valid, all quality limits met\n")
            assert kw["iptal"]() is False
            kw["gunluk"]("polyMesher: bölge b2 tamam (0.1 s): mesh valid, all quality limits met")
            if pm.exists():
                shutil.rmtree(eski, ignore_errors=True)
                os.replace(pm, eski)
                onceki = str(eski)
            write_minimal_polymesh(vaka, [("Inlet", "patch", 1), ("Outlet", "patch", 2), ("Wall", "wall", 1), ("walls", "wall", 1)],
                                   7925 + len(self.cagri))
            (pm / "hucreEslesme").write_text("x")
            (pm / "cellZones").write_text("x")
            (vaka / "yerel_yeniden_ag.json").write_text("{}")
        n = 7925 + len(self.cagri)
        r = {"durum": "tamam", "kip": kip, "yerel": "evet" if kip in ("yerel", "ayni") else "hayir", "uyarilar": [],
             "neden": {"tam": ["önceki ağ durumu yok (ilk ağ)"], "bolgeli_ilk": ["önceki ağ tek parçaydı: tek seferlik bölgeli kuruluş"],
                       "yerel": [], "ayni": ["geometri, ayarlar ve program değişmedi: ağ yeniden üretilmedi"]}[kip],
             "sureler": {"toplam": 0.1}, "ozet": f"durum=tamam kip={kip}"}
        if kip != "ayni":
            kor = 5789 if kip == "yerel" else 0
            r.update(hucre={"toplam": n, "korunan": kor, "yeni": n - kor}, onceki_ag=onceki, bolgeler=[])
        if kip in ("bolgeli_ilk", "yerel"):
            r.update(plan={"eksen": 0, "konumlar": [15.0, 36.0], "tasarim": 1}, kesim_duzlemleri=[[15, 0, 0, 1, 0, 0], [36, 0, 0, 1, 0, 0]],
                     denetim={"gecerli": True, "hatalar": [], "uyarilar": [], "sayilar": {"non_ortho_max": 64.8, "carpiklik_max": 1.5}},
                     bolgeler=[{"ad": "b1", "hucre": 3000, "yeniden_kullanildi": kip == "yerel", "tasarim_bolgesi": False, "neden": "parmak izi değişmedi"},
                               {"ad": "b2", "hucre": 2136, "yeniden_kullanildi": False, "tasarim_bolgesi": True, "neden": "bölge geometrisi değişti"}])
        return r


def sahte_yukle(monkeypatch, sahte):
    monkeypatch.setattr(mp, "load_pmyerel", lambda d: (sahte, None))


# ------------------------------------------------------------------------------------------ ayar
def test_ayar_cozumleme():
    assert mp.yerel_setting({}) == ("kapali", None, [])
    assert mp.yerel_setting(None)[0] == "kapali"
    assert mp.yerel_setting({"yerel_yeniden_ag": "kapali", "yerel_bolge_eksen": "x", "yerel_bolge_konumlar": [1, 2]}) == ("kapali", None, [])
    assert mp.yerel_setting({"yerel_yeniden_ag": "otomatik"}) == ("otomatik", None, [])
    assert mp.yerel_setting({"yerel_yeniden_ag": True})[0] == "otomatik" and mp.yerel_setting({"yerel_yeniden_ag": False})[0] == "kapali"
    m, s, w = mp.yerel_setting({"yerel_yeniden_ag": "Otomatik", "yerel_bolge_eksen": "X", "yerel_bolge_konumlar": [36, 15.0]})
    assert (m, s, w) == ("otomatik", {"eksen": "x", "konumlar": [15.0, 36.0]}, [])
    assert mp.yerel_setting({"yerel_yeniden_ag": "otomatik", "yerel_bolge_eksen": "z", "yerel_bolge_konumlar": "12.5, 40"})[1] == \
        {"eksen": "z", "konumlar": [12.5, 40.0]}
    assert mp.yerel_setting({"yerel_yeniden_ag": "otomatik", "yerel_bolge_eksen": "y", "yerel_bolge_konumlar": 7})[1] == \
        {"eksen": "y", "konumlar": [7.0]}
    for kotu in ({"yerel_bolge_eksen": "q", "yerel_bolge_konumlar": [1, 2]}, {"yerel_bolge_eksen": "x"},
                 {"yerel_bolge_eksen": "x", "yerel_bolge_konumlar": [1, 2, 3]}, {"yerel_bolge_konumlar": [1, 2]},
                 {"yerel_bolge_eksen": "x", "yerel_bolge_konumlar": ["a"]}):
        m, s, w = mp.yerel_setting({"yerel_yeniden_ag": "otomatik", **kotu})
        assert m == "otomatik" and s is None and len(w) == 1 and "sabit tasarım bölgesi" in w[0]
    m, s, w = mp.yerel_setting({"yerel_yeniden_ag": "belki"})
    assert m == "kapali" and "tanınmadı" in w[0]


def test_exe_isareti(tmp_path):
    assert mp.exe_supports_yerel(str(mesher_dir(tmp_path, True, "a") / "polyMesher"))
    assert not mp.exe_supports_yerel(str(mesher_dir(tmp_path, False, "b") / "polyMesher"))
    assert not mp.exe_supports_yerel(str(tmp_path / "yok"))


def test_pmyerel_yukleme(tmp_path):
    yol = list(sys.path)
    mod, neden = mp.load_pmyerel(PMDIR)
    assert neden is None and callable(mod.yerel_ag) and Path(mod.__file__).parent == PMDIR / "pmyerel"
    assert sys.path == yol                                        # mesher dizini sys.path'e eklenmez
    assert mp.load_pmyerel(PMDIR)[0] is mod                       # ikinci çağrı aynı modül
    mod2, neden = mp.load_pmyerel(tmp_path)                       # eski bileşen kopyası: paket yok
    assert mod2 is None and "pmyerel paketi bulunamadı" in neden
    bozuk = tmp_path / "bozuk" / "pmyerel"
    bozuk.mkdir(parents=True)
    (bozuk / "__init__.py").write_text("import olmayan_modul_xyz\n")
    mod3, neden = mp.load_pmyerel(tmp_path / "bozuk")
    assert mod3 is None and "yüklenemedi" in neden
    assert sys.modules.get("pmyerel") is mod                      # başarısız yükleme öncekini bozmaz


# ------------------------------------------------------------------------------------------ ayar kapalı: değişiklik yok
def test_kapaliyken_akis_ve_cfg_ayni(tmp_path, monkeypatch):
    def yuklenmemeli(d):
        raise AssertionError("ayar kapalıyken pmyerel yüklenmemeli")
    monkeypatch.setattr(mp, "load_pmyerel", yuklenmemeli)
    sonuc = {}
    for ad, st in (("yok", {}), ("kapali", {"yerel_yeniden_ag": "kapali", "yerel_bolge_eksen": "x", "yerel_bolge_konumlar": [1, 2]})):
        md = mesher_dir(tmp_path, True, "m_" + ad)
        ctx = mesh_ctx(tmp_path, md, st, wd="w_" + ad)
        r = PolyMesherEngine().update(ctx)
        assert r.ok, r.message
        sonuc[ad] = (r, [c["argv"] for c in calls(md)], (md / "last.cfg").read_text(), (ctx.workdir / "mesh.cfg").read_text(),
                     sorted(p.name for p in ctx.workdir.iterdir()))
    (r0, a0, c0, u0, f0), (r1, a1, c1, u1, f1) = sonuc["yok"], sonuc["kapali"]
    assert a0 == a1 == [["--list", "geometry.step"], [".pm_stage/mesh.cfg"]]
    assert c0 == c1 and u0 == u1 and f0 == f1
    assert "patch Inlet type inlet label Inlet" in c0 and "output fluent .pm_stage/mesh.msh" in c0
    assert set(r0.outputs) == set(r1.outputs) and "yerel_ag" not in r0.outputs
    assert r0.outputs["cells"] == r1.outputs["cells"] == 6200 and os.path.isfile(r1.outputs["fluent_msh"])
    assert "yerel" not in r0.message and "yerel" not in r1.message
    assert "yerel_durum" not in f0


# ------------------------------------------------------------------------------------------ ayar açık (sahte pmyerel)
def test_acikken_pmyerel_cagrilir_ve_cikti_benimsenir(tmp_path, monkeypatch):
    md = mesher_dir(tmp_path)
    sahte = SahtePmyerel(kipler=("bolgeli_ilk",))
    sahte_yukle(monkeypatch, sahte)
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik", "yerel_bolge_eksen": "x", "yerel_bolge_konumlar": [36, 15],
                                  "run_mode": "parallel", "nprocs": 3})
    wd = ctx.workdir
    eski_omp = os.environ.get("OMP_NUM_THREADS")
    r = PolyMesherEngine().update(ctx)
    assert r.ok, r.message
    assert [c["argv"] for c in calls(md)] == [["--list", "geometry.step"]]       # düz polyMesher koşusu yapılmadı
    (c,) = sahte.cagri
    assert c["exe"] == str(md / "polyMesher") and c["cfg"] == wd / "mesh.cfg" and c["durum"] == wd / "yerel_durum"
    assert c["kw"]["sabit_duzlemler"] == {"eksen": "x", "konumlar": [15.0, 36.0]}
    assert callable(c["kw"]["gunluk"]) and callable(c["kw"]["iptal"])
    assert c["omp"] == "3" and c["path"].startswith(str(md) + os.pathsep)         # koşu ortamı; sonra geri alınır
    assert os.environ.get("OMP_NUM_THREADS") == eski_omp
    cfg = c["cfg_metni"].splitlines()
    assert "geometry geometry.step" in cfg and "output openfoam foamCase" in cfg and "threads 3" in cfg
    assert "patch Inlet type inlet faces 1" in cfg and "patch Outlet type outlet faces 2 5" in cfg and "patch Wall type wall faces 3" in cfg
    assert not any(" label " in l for l in cfg if l.startswith("patch "))        # pmyerel label yamayı bölgelere taşıyamaz
    assert not any(l.startswith(("output fluent", "surfaceLoad", "surfaceSave")) for l in cfg)
    o = r.outputs
    assert o["foam_case"] == str(wd / "foamCase") and o["cells"] == 7926 and o["fluent_msh"] is None and o["verdict"] == "valid"
    assert {p["name"]: p["type"] for p in o["patches"]} == {"Inlet": "inlet", "Outlet": "outlet", "Wall": "wall", "walls": "wall"}
    assert r.out_params == {"cells": 7926.0, "non_orthogonality_max": 64.8, "skewness_max": 1.5, "orthogonal_quality_min": 0.3}
    y = o["yerel_ag"]
    assert y["kip"] == "bolgeli_ilk" and y["hucre"] == {"toplam": 7926, "korunan": 0, "yeni": 7926} and y["kesim"] == "x = 15, 36"
    assert y["hucre_eslesme"] == str(wd / "foamCase" / "constant" / "polyMesh" / "hucreEslesme") and os.path.isfile(y["hucre_eslesme"])
    assert y["onceki_ag"] is None and y["durum_dizini"] == str(wd / "yerel_durum") and os.path.isfile(y["kayit"])
    assert "bölgeli ilk kuruluş" in r.message and "kesim x = 15, 36" in r.message and "tek seferlik bölgeli kuruluş" in r.message
    assert "Fluent .msh" in r.message
    gunluk = "\n".join(ctx.lines)
    assert "[yerel ağ] polyMesher: bölge b2 (tasarım bölgesi) ..." in gunluk
    assert "non-orthogonality max 50.5 avg 9" in gunluk                          # bölge polyMesher günlüğü hücre günlüğüne akar
    assert "Yerel yeniden ağlama özeti" in gunluk and "sabit tasarım bölgesi (x = 15, 36)" in gunluk
    dosya = (wd / "polyMesher.log").read_text(encoding="utf-8")
    assert "RESULT: mesh valid, all quality limits met" in dosya and "[yerel ağ] kip: bolgeli_ilk" in dosya
    assert not (wd / ".pm_stage").exists()


def test_durum_dizini_ve_onceki_ag_ikinci_guncellemede_kalir(tmp_path, monkeypatch):
    md = mesher_dir(tmp_path)
    sahte = SahtePmyerel(kipler=("tam", "bolgeli_ilk", "yerel", "ayni"))
    sahte_yukle(monkeypatch, sahte)
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik"})
    wd, eng = ctx.workdir, PolyMesherEngine()
    r1 = eng.update(ctx)
    assert r1.ok and r1.outputs["yerel_ag"]["kip"] == "tam" and r1.outputs["yerel_ag"]["onceki_ag"] is None
    assert sahte.cagri[0]["kw"]["sabit_duzlemler"] is None
    isaret = wd / "yerel_durum" / "bolgeler" / "onbellek.txt"
    isaret.write_text("x")
    assert (wd / "yerel_durum" / mp.YEREL_CONTEXT).is_file()
    ctx.cell.outputs = r1.outputs
    r2 = eng.update(ctx)
    assert r2.ok and r2.outputs["yerel_ag"]["kip"] == "bolgeli_ilk"
    assert isaret.is_file() and json.loads((wd / "yerel_durum" / "durum.json").read_text()) == {"n": 2}
    onceki = wd / "foamCase" / "constant" / "polyMesh.onceki"
    assert r2.outputs["yerel_ag"]["onceki_ag"] == str(onceki) and read_counts(onceki.parent.parent)["nCells"] == 7927
    assert "nCells:7926" in (onceki / "owner").read_text()                        # önceki ağ gerçekten bir önceki
    ctx.cell.outputs = r2.outputs
    r3 = eng.update(ctx)
    y = r3.outputs["yerel_ag"]
    assert r3.ok and y["kip"] == "yerel" and y["yerel"] == "evet" and y["hucre"] == {"toplam": 7928, "korunan": 5789, "yeni": 2139}
    assert "5789 hücre korundu, 2139 hücre yeniden ağlandı" in r3.message and isaret.is_file()
    assert any("bölge b1: 3000 hücre, önbellekten" in l for l in ctx.lines)
    ctx.cell.outputs = r3.outputs
    r4 = eng.update(ctx)                                                         # değişiklik yok: ağ ve ölçüler aynen
    y4 = r4.outputs["yerel_ag"]
    assert r4.ok and y4["kip"] == "ayni" and r4.outputs["cells"] == 7928 and r4.out_params == r3.out_params
    assert y4["hucre"] == y["hucre"] and y4["hucre_eslesme"] == y["hucre_eslesme"] and y4["onceki_ag"] == str(onceki)
    assert "ağ yeniden üretilmedi" in r4.message
    assert len(sahte.cagri) == 4 and all(c["durum"] == wd / "yerel_durum" for c in sahte.cagri)


def test_ag_baska_yolla_yenilenince_durum_sifirlanir(tmp_path, monkeypatch):
    md = mesher_dir(tmp_path)
    sahte = SahtePmyerel(kipler=("tam",))
    sahte_yukle(monkeypatch, sahte)
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik"})
    wd, eng = ctx.workdir, PolyMesherEngine()
    assert eng.update(ctx).ok
    isaret = wd / "yerel_durum" / "bolgeler" / "onbellek.txt"
    isaret.write_text("x")
    ctx.cell.settings["yerel_yeniden_ag"] = "kapali"                             # normal koşu: ağ tek parça yenilenir
    r = eng.update(ctx)
    assert r.ok and "yerel_ag" not in r.outputs and r.outputs["cells"] == 6200
    assert not (wd / "foamCase" / "constant" / "polyMesh" / "hucreEslesme").exists()   # bayat eşleme kalmaz
    assert isaret.is_file()                                                      # kapalı akış durum dizinine dokunmaz
    ctx.cell.settings["yerel_yeniden_ag"] = "otomatik"
    del ctx.lines[:]
    r = eng.update(ctx)
    assert r.ok and not isaret.exists()                                          # bayat önbellek kullanılmaz
    assert any("durum sıfırlandı" in l for l in ctx.lines)


# ------------------------------------------------------------------------------------------ geri dönüş yolları
def test_eski_exe_normal_aga_doner(tmp_path, monkeypatch):
    md = mesher_dir(tmp_path, yeni=False)
    sahte = SahtePmyerel()
    sahte_yukle(monkeypatch, sahte)
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik"})
    r = PolyMesherEngine().update(ctx)
    assert r.ok and not sahte.cagri
    assert calls(md)[-1]["argv"] == [".pm_stage/mesh.cfg"] and r.outputs["cells"] == 6200
    assert "patch Inlet type inlet label Inlet" in (md / "last.cfg").read_text()  # akış aynen normal koşu
    y = r.outputs["yerel_ag"]
    assert y["kip"] == "tam" and y["yerel"] == "hayir" and "--faces-json" in y["neden"][0] and "yeniden derleyin" in y["neden"][0]
    assert "yerel yeniden ağ yapılmadı" in r.message and "--faces-json" in r.message
    assert any(l.startswith("UYARI: yerel yeniden ağ yapılamıyor") for l in ctx.lines)
    assert os.path.isfile(r.outputs["fluent_msh"]) and not (ctx.workdir / "yerel_durum").exists()


def test_paket_yoksa_normal_aga_doner(tmp_path):
    md = mesher_dir(tmp_path)                                                    # exe yeni ama dizinde pmyerel yok
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik"})
    r = PolyMesherEngine().update(ctx)
    assert r.ok and r.outputs["cells"] == 6200 and "pmyerel paketi bulunamadı" in r.outputs["yerel_ag"]["neden"][0]
    assert "pmyerel paketi bulunamadı" in r.message


def test_hpc_normal_aga_doner(tmp_path, monkeypatch):
    from workbench.engines.base import run_process
    md = mesher_dir(tmp_path)
    sahte = SahtePmyerel()
    sahte_yukle(monkeypatch, sahte)
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik"})
    monkeypatch.setattr(PolyMesherEngine, "run_loc", lambda self, c: ("hpc", 4))

    def yerelde(self, c, prof, wd, n, surface_load, out_lines):                  # küme yerine burada koştur
        return run_process([self.backend(c), f"{mp.STAGE}/mesh.cfg"], cwd=wd, capture=out_lines)
    monkeypatch.setattr(PolyMesherEngine, "_run_hpc", yerelde)
    r = PolyMesherEngine().update(ctx)
    assert r.ok, r.message
    assert not sahte.cagri and "HPC" in r.outputs["yerel_ag"]["neden"][0] and "HPC" in r.message


def test_pmyerel_beklenmeyen_hata_normal_aga_doner(tmp_path, monkeypatch):
    md = mesher_dir(tmp_path)
    sahte = SahtePmyerel(hata=RuntimeError("bozuk durum"))
    sahte_yukle(monkeypatch, sahte)
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik"})
    r = PolyMesherEngine().update(ctx)
    assert r.ok and len(sahte.cagri) == 1 and r.outputs["cells"] == 6200
    assert "RuntimeError: bozuk durum" in r.outputs["yerel_ag"]["neden"][0]
    assert calls(md)[-1]["argv"] == [".pm_stage/mesh.cfg"]


def test_pmyerel_hata_sonucu_onceki_ciktiyi_korur(tmp_path, monkeypatch):
    md = mesher_dir(tmp_path)
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "kapali"})
    eng = PolyMesherEngine()
    assert eng.update(ctx).ok
    isaret = ctx.workdir / "foamCase" / "eski.txt"
    isaret.write_text("x")
    sahte_yukle(monkeypatch, SahtePmyerel(durum="hata"))
    ctx.cell.settings["yerel_yeniden_ag"] = "otomatik"
    r = eng.update(ctx)
    assert not r.ok and "yerel yeniden ağ" in r.message and "polyMesher başarısız" in r.message
    assert isaret.exists() and read_counts(ctx.workdir / "foamCase")["nCells"] == 6200


def test_iptal(tmp_path, monkeypatch):
    md = mesher_dir(tmp_path)
    sahte_yukle(monkeypatch, SahtePmyerel(durum="iptal"))
    ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik"})
    r = PolyMesherEngine().update(ctx)
    assert not r.ok and r.message == "İptal edildi"
    # iptal geri çağrısı hücrenin iptal olayını izler
    olay_ctx = mesh_ctx(tmp_path, md, {"yerel_yeniden_ag": "otomatik"}, wd="B3")
    gorulen = []

    class Iptalci(SahtePmyerel):
        def yerel_ag(self, exe, cfg, durum, **kw):
            gorulen.append(kw["iptal"]())
            olay_ctx.cancel.set()
            gorulen.append(kw["iptal"]())
            return {"durum": "iptal", "neden": ["iptal edildi"]}
    sahte_yukle(monkeypatch, Iptalci())
    assert not PolyMesherEngine().update(olay_ctx).ok and gorulen == [False, True]


def test_gunluk_aktarimi(tmp_path):
    durum = tmp_path / "durum"
    eski = durum / "bolgeler" / "b1" / "gunluk.txt"
    eski.parent.mkdir(parents=True)
    eski.write_text("eski kosu satiri\n")                                        # önceki güncellemeden kalan günlük
    satirlar = []
    g = mp._YerelLog(durum, satirlar.append, tmp_path / "polyMesher.log")
    g.message("kip: yerel")
    g.message("polyMesher: bölge b2 (tasarım bölgesi) ...")
    yeni = durum / "bolgeler" / "b2" / "gunluk.txt"
    yeni.parent.mkdir(parents=True)
    with open(yeni, "wb") as f:
        f.write(b"satir 1\nyarim")
        f.flush()
        g.pump()
        assert satirlar[-1] == "satir 1"
        f.write(b" satir\nRESULT: mesh valid")
    g.message("polyMesher: bölge b2 tamam (1.0 s): mesh valid")
    g.close()
    assert satirlar == ["[yerel ağ] kip: yerel", "[yerel ağ] polyMesher: bölge b2 (tasarım bölgesi) ...", "satir 1", "yarim satir",
                        "RESULT: mesh valid", "[yerel ağ] polyMesher: bölge b2 tamam (1.0 s): mesh valid"]
    assert (tmp_path / "polyMesher.log").read_text(encoding="utf-8").splitlines() == satirlar


# ------------------------------------------------------------------------------------------ gerçek polyMesher (PM_BIN)
PM = os.environ.get("PM_BIN")
try:
    import gmsh  # noqa: F401
    GMSH = True
except Exception:  # pragma: no cover
    GMSH = False


def _kutu(yol, delikler, L=60.0):
    """L x 20 x 20 kutu, z boyunca silindirik delikler [(cx, r), ...] (bilesenler/polymesher/tests/test_yerel_e2e.py ile aynı)."""
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("m")
        b = gmsh.model.occ.addBox(0, 0, 0, L, 20, 20)
        c = [(3, gmsh.model.occ.addCylinder(x, 10, -1, 0, 0, 22, r)) for x, r in delikler]
        gmsh.model.occ.cut([(3, b)], c)
        gmsh.model.occ.synchronize()
        gmsh.write(str(yol))
    finally:
        gmsh.finalize()


@pytest.mark.skipif(not PM or not os.path.isfile(PM or "") or not GMSH, reason="PM_BIN (yeni kipli polyMesher) ve gmsh modülü gerekir")
def test_gercek_polymesher_uctan_uca(tmp_path, monkeypatch):
    monkeypatch.delenv("POLYMESHER", raising=False)
    md = tmp_path / "mesher"
    md.mkdir()
    os.symlink(PM, md / "polyMesher")
    os.symlink(PMDIR / "pmyerel", md / "pmyerel")
    step = tmp_path / "up" / "geometry.step"
    step.parent.mkdir()
    geo = make_cell("A2", CellType.GEOMETRY, outputs={"step": str(step)})
    cell = make_cell("A3", CellType.MESH, settings={
        "yerel_yeniden_ag": "otomatik",
        "cfg_text": "scale 0.001\nmesher mimesh\nminSize 0.3\nmaxSize 2\nmaxNonOrtho 70\nmaxSkewness 4\n"
                    "layers n 3 growth 1.2 transition 0.272 patches @walls\n",
        "zones": [{"name": "inlet", "type": "inlet", "faces": [1]}, {"name": "outlet", "type": "outlet", "faces": [6]}]})
    ctx = make_ctx(cell, tmp_path / "A3", inputs=[geo], tool_settings=settings(mesher_dir=str(md)))
    eng = PolyMesherEngine()
    wd = ctx.workdir
    pmdir = wd / "foamCase" / "constant" / "polyMesh"
    sonuc = []
    for delikler in ([(30.0, 4.0)], [(31.0, 4.0)], [(31.5, 3.5)], [(31.5, 3.5)]):
        _kutu(step, delikler)
        r = eng.update(ctx)
        assert r.ok, r.message + "\n" + "\n".join(ctx.lines[-40:])
        ctx.cell.outputs = r.outputs
        sonuc.append(r)
        y = r.outputs["yerel_ag"]
        assert r.outputs["cells"] == read_counts(wd / "foamCase")["nCells"] == y["hucre"]["toplam"] > 1000
        assert y["hucre_eslesme"] == str(pmdir / "hucreEslesme") and (pmdir / "hucreEslesme").is_file()
        assert (pmdir / "cellZones").is_file() and (wd / "foamCase" / "yerel_yeniden_ag.json").is_file()
        assert {p["name"]: p["type"] for p in r.outputs["patches"]} == {"inlet": "inlet", "outlet": "outlet", "walls": "wall"}
        assert 0 < r.out_params["non_orthogonality_max"] <= 70 and 0 < r.out_params["skewness_max"] <= 4
        assert r.outputs["verdict"] == "valid" and r.outputs["fluent_msh"] is None
    assert [r.outputs["yerel_ag"]["kip"] for r in sonuc] == ["tam", "bolgeli_ilk", "yerel", "ayni"]
    y = sonuc[2].outputs["yerel_ag"]
    assert y["yerel"] == "evet" and y["hucre"]["korunan"] > y["hucre"]["yeni"] > 0
    assert y["kesim"].startswith("x = ") and len(y["kesim_duzlemleri"]) == 2
    assert y["onceki_ag"] == str(wd / "foamCase" / "constant" / "polyMesh.onceki") and os.path.isdir(y["onceki_ag"])
    assert [b["yeniden_kullanildi"] for b in y["bolgeler"]] == [True, False, True]
    assert "hücre korundu" in sonuc[2].message and (wd / "yerel_durum" / "durum.json").is_file()
    # hücre eşlemesi önceki ağla tutarlı (korunan hücrelerin merkez ve hacmi aynı)
    pmy, _ = mp.load_pmyerel(md)
    d = pmy.eslesme_dogrula(wd / "foamCase", y["onceki_ag"])
    assert d["gecerli"], d["hatalar"]
    assert d["korunan"] == y["hucre"]["korunan"]
    assert sonuc[3].out_params == sonuc[2].out_params and sonuc[3].outputs["yerel_ag"]["hucre"] == y["hucre"]
    gunluk = "\n".join(ctx.lines)
    assert "RESULT: mesh valid" in gunluk and "kip: yerel (yalnız değişen bölge ağlandı)" in gunluk
