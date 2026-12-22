"""`python -m rrs <komut>` — ajanın kullandığı tek giriş noktası. Her komut stdout'a JSON yazar.

Çıkış kodu: 0 = tamam, 2 = adım tamamlanamadı (eksik ister, araç yok, ister/kural ihlali...), 1 = beklenmeyen hata.
Çalışma dizini düzeni: <calisma>/01_on_tasarim, 02_cad, 03_ag, 04_cfd_soguk, 05_cfd_reaktif, 06_optimizasyon.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

TAMAM = {"tamam", "betik_yazildi", "cfg_yazildi"}


def _yaz(d) -> int:
    d = {k: v for k, v in d.items() if not k.startswith("_")} if isinstance(d, dict) else d
    sys.stdout.write(json.dumps(d, indent=1, ensure_ascii=False, default=str) + "\n")
    return 0 if not isinstance(d, dict) or d.get("durum", "tamam") in TAMAM else 2


def _tasarim(a) -> dict:
    from . import on_tasarim
    yol = a.tasarim or Path(a.calisma) / "01_on_tasarim" / "tasarim.json"
    p = on_tasarim.tasarim_yukle(yol)
    for s in getattr(a, "set", None) or []:
        k, v = s.split("=", 1)
        try:
            p[k] = json.loads(v)
        except json.JSONDecodeError:
            p[k] = v
    return p


def _isterler(a) -> dict:
    from . import isterler
    return isterler.yukle(a.isterler)


def k_araclar(a):
    from .yollar import araclar
    return _yaz({"durum": "tamam", **araclar()})


def k_isterler_dogrula(a):
    from . import isterler
    d = isterler.dogrula(_isterler(a), a.asama)
    return _yaz({"durum": "tamam" if d["gecerli"] else "eksik_ister", **d})


def k_on_tasarim(a):
    from . import on_tasarim
    return _yaz(on_tasarim.on_tasarim(_isterler(a), Path(a.calisma) / "01_on_tasarim"))


def k_hesapla(a):
    from . import kurallar, on_tasarim
    p = _tasarim(a)
    r = on_tasarim.hesapla(p, a.imalat)
    v = r["degerler"]
    anahtar = a.anahtar or ["m_t", "split_p", "S_mw", "Sp_e", "Ss", "dp_req", "ACd", "D_max", "L_tot", "D_t", "wall_min",
                            "gap_min", "U_c", "Re_c", "req_all_ok", "req_n_viol"]
    return _yaz({"durum": "tamam" if not r["hatalar"] else "geometri_hatasi",
                 "degerler": {k: v.get(k) for k in anahtar}, "isterler": r["isterler"],
                 "kural_ozeti": kurallar.ozet(r["kurallar"]), "hatalar": r["hatalar"], "uyarilar": r["uyarilar"]})


def k_ciz(a):
    from . import mitcad
    return _yaz(mitcad.ciz(_tasarim(a), Path(a.calisma) / "02_cad", sektor=not a.tam_daire,
                           yalniz_betik=a.yalniz_betik))


def k_ag(a):
    from . import ag
    return _yaz(ag.ag_olustur(_tasarim(a), Path(a.calisma) / "02_cad", Path(a.calisma) / "03_ag",
                              cekirdek=a.cekirdek, calistir=not a.yalniz_cfg))


def _sektor(a) -> dict:
    meta = Path(a.calisma) / "02_cad" / "mitcad_meta.json"
    return json.loads(meta.read_text(encoding="utf-8"))["sektor"]


def k_cfd_kur(a):
    from . import cfd
    hedef = Path(a.calisma) / ("04_cfd_soguk" if a.mod == "soguk" else "05_cfd_reaktif")
    ag_vaka = a.ag_vakasi or Path(a.calisma) / "03_ag" / "openfoam_vaka"
    return _yaz(cfd.vaka_kur(_tasarim(a), _isterler(a), ag_vaka, hedef, _sektor(a), a.mod,
                                 getattr(a, "fgm_tablosu", None)))


def k_cfd_calistir(a):
    from . import cfd
    return _yaz(cfd.calistir(a.vaka))


def k_degerlendir(a):
    from . import degerlendir
    return _yaz(degerlendir.degerlendir(a.vaka, _tasarim(a), _isterler(a)))


def k_kalibre(a):
    from . import degerlendir, on_tasarim
    from .kaynak import Defter
    p = _tasarim(a)
    s = json.loads(Path(a.sonuc).read_text(encoding="utf-8"))
    q, kayit = degerlendir.kalibre(p, s, Path(a.sonuc).parent.parent.name)
    on_tasarim.tasarim_kaydet(a.cikti, q, meta={"uretici": "rrs kalibre", **kayit})
    df = Defter("kalibrasyon")
    for k in ("prim_cd", "sec_cd"):
        df.ekle(f"param.{k}", q[k], "", kayit["kaynak"], kayit["varsayim"])
    df.kaydet(Path(a.cikti).with_name("defter_kalibrasyon.json"))
    return _yaz({"durum": "tamam", "tasarim": a.cikti, **kayit})


def k_optimize(a):
    from . import optimizasyon
    problem = json.loads(Path(a.problem).read_text(encoding="utf-8"))
    ist = _isterler(a) if a.isterler else None
    imalat = (ist or {}).get("imalat") or a.imalat
    return _yaz(optimizasyon.optimize(problem, _tasarim(a), imalat, Path(a.calisma) / "06_optimizasyon", ist))


def k_rapor(a):
    from .rapor import rapor
    metin = rapor(a.calisma)
    yol = Path(a.calisma) / "rapor_sayisal.md"
    yol.write_text(metin, encoding="utf-8")
    return _yaz({"durum": "tamam", "rapor": str(yol)})


def k_denetle(a):
    from .kaynak import Defter, denetle
    from .rapor import defterleri_bul
    defterler = [Defter.yukle(y) for y in defterleri_bul(a.calisma)]
    kaynaksiz = denetle(Path(a.metin).read_text(encoding="utf-8"), defterler)
    return _yaz({"durum": "tamam" if not kaynaksiz else "kaynaksiz_sayi", "defter_sayisi": len(defterler),
                 "kaynaksiz": kaynaksiz})


def k_akis(a):
    """Önceden tanımlı zincir: on-tasarim → ciz → ag → cfd-kur soguk → cfd-calistir → degerlendir (ilk hatada durur)."""
    from . import ag, cfd, degerlendir, isterler, mitcad, on_tasarim
    ist = isterler.yukle(a.isterler)
    c = Path(a.calisma)
    adimlar = a.adimlar.split(",")
    rapor = {}

    def bitir(ad, r):
        rapor[ad] = {k: v for k, v in r.items() if not k.startswith("_")}
        return r.get("durum") in TAMAM

    if "on_tasarim" in adimlar and not bitir("on_tasarim", on_tasarim.on_tasarim(ist, c / "01_on_tasarim")):
        return _yaz({"durum": "durdu", "adim": "on_tasarim", "adimlar": rapor})
    p = on_tasarim.tasarim_yukle(c / "01_on_tasarim" / "tasarim.json")
    if "ciz" in adimlar:
        r = mitcad.ciz(p, c / "02_cad")
        if not bitir("ciz", r) or r["durum"] != "tamam":
            return _yaz({"durum": "durdu", "adim": "ciz", "adimlar": rapor})
    if "ag" in adimlar:
        r = ag.ag_olustur(p, c / "02_cad", c / "03_ag")
        if not bitir("ag", r) or r["durum"] != "tamam":
            return _yaz({"durum": "durdu", "adim": "ag", "adimlar": rapor})
    sek = json.loads((c / "02_cad" / "mitcad_meta.json").read_text(encoding="utf-8"))["sektor"] \
        if (c / "02_cad" / "mitcad_meta.json").is_file() else None
    for mod, dz in (("soguk", "04_cfd_soguk"), ("reaktif", "05_cfd_reaktif")):
        if f"cfd_{mod}" not in adimlar:
            continue
        r = cfd.vaka_kur(p, ist, c / "03_ag" / "openfoam_vaka", c / dz, sek, mod)
        if not bitir(f"cfd_{mod}_kur", r):
            return _yaz({"durum": "durdu", "adim": f"cfd_{mod}_kur", "adimlar": rapor})
        r = cfd.calistir(c / dz)
        if not bitir(f"cfd_{mod}_calistir", r):
            return _yaz({"durum": "durdu", "adim": f"cfd_{mod}_calistir", "adimlar": rapor})
        bitir(f"degerlendir_{mod}", degerlendir.degerlendir(c / dz, p, ist))
    return _yaz({"durum": "tamam", "adimlar": rapor})


def ayristirici() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="rrs", description="Radyal-radyal swirler tasarım araçları")
    alt = ap.add_subparsers(dest="komut", required=True)

    def k(ad, fn, yardim):
        s = alt.add_parser(ad, help=yardim)
        s.set_defaults(fn=fn)
        return s

    k("araclar", k_araclar, "bulunan dış araçlar (mitcad-cli, polyMesher, OpenFOAM)")
    s = k("isterler-dogrula", k_isterler_dogrula, "isterler dosyasını doğrula, eksikleri listele")
    s.add_argument("--isterler", required=True)
    s.add_argument("--asama", default="on_tasarim", choices=("on_tasarim", "cfd", "reaktif"))
    s = k("on-tasarim", k_on_tasarim, "isterlerden ön tasarım")
    s.add_argument("--isterler", required=True)
    s.add_argument("--calisma", required=True)
    for ad, fn, yardim in (("hesapla", k_hesapla, "bir tasarımın analitik hesabı + kurallar"),
                           ("ciz", k_ciz, "MitCad betiği / çizim / adlı STEP"),
                           ("ag", k_ag, "polyMesher cfg ve ağ"),
                           ("cfd-kur", k_cfd_kur, "MiHAD Corrected vakası yaz"),
                           ("degerlendir", k_degerlendir, "CFD sonuçlarını değerlendir"),
                           ("kalibre", k_kalibre, "CFD C_d'si ile tasarımı kalibre et"),
                           ("optimize", k_optimize, "parametre optimizasyonu")):
        s = k(ad, fn, yardim)
        s.add_argument("--calisma", default=".")
        s.add_argument("--tasarim", help="tasarim.json (yoksa <calisma>/01_on_tasarim/tasarim.json)")
        s.add_argument("--set", action="append", help="anahtar=değer (yalnız kullanıcı/optimizasyon kaynaklı)")
        if ad == "hesapla":
            s.add_argument("--imalat", default=None)
            s.add_argument("--anahtar", action="append")
        if ad == "ciz":
            s.add_argument("--yalniz-betik", action="store_true")
            s.add_argument("--tam-daire", action="store_true")
        if ad == "ag":
            s.add_argument("--cekirdek", default="gmsh", choices=("gmsh", "mimesh"))
            s.add_argument("--yalniz-cfg", action="store_true")
        if ad in ("cfd-kur", "degerlendir", "optimize"):
            s.add_argument("--isterler", required=(ad != "optimize"))
        if ad == "cfd-kur":
            s.add_argument("--mod", default="soguk", choices=("soguk", "reaktif"))
            s.add_argument("--ag-vakasi")
            s.add_argument("--fgm-tablosu", help="reaktif: table.npz içeren klasör (FoamStudio çıktısı)")
        if ad == "degerlendir":
            s.add_argument("--vaka", required=True)
        if ad == "kalibre":
            s.add_argument("--sonuc", required=True, help="degerlendirme/sonuc.json")
            s.add_argument("--cikti", required=True)
        if ad == "optimize":
            s.add_argument("--problem", required=True)
            s.add_argument("--imalat", default=None)
    s = k("cfd-calistir", k_cfd_calistir, "çözücü + örnekleme")
    s.add_argument("--vaka", required=True)
    s = k("akis", k_akis, "zincir: on_tasarim,ciz,ag,cfd_soguk,cfd_reaktif")
    s.add_argument("--isterler", required=True)
    s.add_argument("--calisma", required=True)
    s.add_argument("--adimlar", default="on_tasarim,ciz,ag,cfd_soguk")
    s = k("rapor", k_rapor, "defterlerden sayısal rapor (rapor_sayisal.md)")
    s.add_argument("--calisma", required=True)
    s = k("denetle", k_denetle, "metindeki sayıların kaynağını denetle")
    s.add_argument("--calisma", required=True)
    s.add_argument("--metin", required=True)
    return ap


def main(argv=None) -> int:
    a = ayristirici().parse_args(argv)
    try:
        return a.fn(a)
    except SystemExit:
        raise
    except Exception as exc:  # beklenmeyen: ajan iletiyi kullanıcıya aktarır, sayı uydurmaz
        sys.stdout.write(json.dumps({"durum": "hata", "hata": f"{type(exc).__name__}: {exc}",
                                     "iz": traceback.format_exc(limit=4)}, ensure_ascii=False) + "\n")
        return 1
