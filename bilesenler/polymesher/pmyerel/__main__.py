"""pmyerel komut satırı. Her komut stdout'a JSON yazar; çıkış kodu 0 = tamam, 2 = hata / ret.

  python -m pmyerel calistir --exe polyMesher --cfg vaka.cfg --durum durum_dizini [--step yeni.step] [--cikis vaka]
                             [--eksen x --duzlem 12.5 --duzlem 30 [--tasarim 1]] [--eksenler x,y,z] [--k 2] [--yerel-k 1]
                             [--ek-pay 0] [--en-cok-oran 0.6] [--tam] [--onceki-saklama] [--denetim arayuz|tam|yok] [--ascii]
                             [--boyut-kapali] [--arayuz-boyut on|buffer|off]
  python -m pmyerel yuzler   --exe polyMesher model.step [--cekirdek mimesh|gmsh]
  python -m pmyerel fark     --exe polyMesher --eski eski.step --yeni yeni.step [--cfg-eski a.cfg] [--cfg-yeni b.cfg]
  python -m pmyerel bolge    --exe polyMesher --eski eski.step --yeni yeni.step --cfg yeni.cfg [--k 2] [--eksenler x]
  python -m pmyerel birlestir --cikis vaka b1Vaka b2Vaka [b3Vaka ...] [--arayuz arayuz_1:0:1 ...]
  python -m pmyerel denetle  vaka
  python -m pmyerel eslesme  yeni_vaka eski_vaka        (hucreEslesme denetimi; eski: <vaka>/constant/polyMesh.onceki)
  python -m pmyerel durum    --durum durum_dizini
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _yaz(d, kod=0) -> int:
    sys.stdout.write(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
    return kod


def _yuzler(exe, step, cekirdek, gecici=None):
    """Kullanıcının dizinine dosya bırakmamak için STEP geçici dizine kopyalanır."""
    import shutil
    import tempfile
    from . import surec
    with tempfile.TemporaryDirectory(prefix="pmyerel_") as td:
        hedef = Path(td) / "geometri.step"
        shutil.copyfile(step, hedef)
        return surec.yuzler_json(exe, hedef, cekirdek=cekirdek)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m pmyerel", description="polyMesher yerel yeniden ağ (tasarım bölgesi)")
    sub = p.add_subparsers(dest="komut", required=True)
    c = sub.add_parser("calistir", help="tam / bölgeli / yerel ağ: tek çağrı")
    c.add_argument("--exe", required=True)
    c.add_argument("--cfg", required=True)
    c.add_argument("--durum", required=True, help="durum / önbellek dizini")
    c.add_argument("--step")
    c.add_argument("--cikis")
    c.add_argument("--eksen", default="x", help="sabitlenen düzlemlerin ekseni")
    c.add_argument("--duzlem", type=float, action="append", help="sabitlenen kesim düzlemi konumu (yinelenebilir)")
    c.add_argument("--tasarim", type=int, help="sabitlenen tasarım bölgesinin sırası (0'dan)")
    c.add_argument("--eksenler", help="otomatik seçimde denenecek eksenler, ör. x ya da x,y")
    c.add_argument("--k", type=float, default=2.0)
    c.add_argument("--yerel-k", type=float, default=1.0)
    c.add_argument("--ek-pay", type=float, default=0.0)
    c.add_argument("--en-cok-oran", type=float, default=0.6)
    c.add_argument("--tolerans", type=float, default=1e-6)
    c.add_argument("--tam", action="store_true", help="tam (tek parça) ağı zorla")
    c.add_argument("--onceki-saklama", action="store_true", help="üzerine yazılan ağı polyMesh.onceki olarak saklama")
    c.add_argument("--boyut-kapali", action="store_true", help="bölgeden bağımsız boyut alanını kullanma (her bölge kendi boyutunu hesaplar)")
    c.add_argument("--arayuz-boyut", choices=["on", "buffer", "off"], default=None, help="okuyan bölgelerde interfaceSizing (vars. off)")
    c.add_argument("--denetim", choices=["arayuz", "tam", "yok"], default="arayuz", help="birleşik ağın bağımsız denetimi (vars. arayuz)")
    c.add_argument("--ascii", action="store_true", help="birleşik ağı ASCII yaz")
    c.add_argument("--cekirdek", choices=["mimesh", "gmsh"])
    c.add_argument("--zaman-asimi", type=float)
    c.add_argument("--sessiz", action="store_true")
    y = sub.add_parser("yuzler", help="STEP yüz imzaları")
    y.add_argument("--exe", required=True)
    y.add_argument("step")
    y.add_argument("--cekirdek", default="mimesh")
    f = sub.add_parser("fark", help="eski / yeni STEP yüz farkı")
    b = sub.add_parser("bolge", help="tasarım bölgesi önerisi")
    for q in (f, b):
        q.add_argument("--exe", required=True)
        q.add_argument("--eski", required=True)
        q.add_argument("--yeni", required=True)
        q.add_argument("--cekirdek", default="mimesh")
        q.add_argument("--tolerans", type=float, default=1e-6)
    f.add_argument("--cfg-eski")
    f.add_argument("--cfg-yeni")
    b.add_argument("--cfg", required=True)
    b.add_argument("--k", type=float, default=2.0)
    b.add_argument("--ek-pay", type=float, default=0.0)
    b.add_argument("--en-cok-oran", type=float, default=0.6)
    b.add_argument("--eksenler")
    m = sub.add_parser("birlestir", help="bölge ağlarını tek polyMesh'e birleştir")
    m.add_argument("--cikis", required=True)
    m.add_argument("bolgeler", nargs="+")
    m.add_argument("--arayuz", action="append", help="ad:a:b (bölge sıraları); verilmezse arayuz_<i>: i-1 ile i")
    m.add_argument("--ascii", action="store_true")
    d = sub.add_parser("denetle", help="polyMesh'in bağımsız denetimi")
    d.add_argument("vaka")
    es = sub.add_parser("eslesme", help="hucreEslesme denetimi (korunan hücreler eski ağla aynı mı)")
    es.add_argument("yeni")
    es.add_argument("eski")
    s = sub.add_parser("durum", help="durum dizininin özeti")
    s.add_argument("--durum", required=True)
    a = p.parse_args(argv)

    from . import bolge as _bolge, cfg as _cfg, fark as _fark, kes as _kes, onbellek, polymesh, surec
    try:
        if a.komut == "calistir":
            from .calistir import calistir
            sabit = {"eksen": a.eksen, "konumlar": a.duzlem, "tasarim": a.tasarim} if a.duzlem else None
            r = calistir(a.exe, a.cfg, a.durum, step=a.step, cikis=a.cikis, sabit_duzlemler=sabit,
                         eksenler=a.eksenler.split(",") if a.eksenler else None, k=a.k, yerel_k=a.yerel_k, ek_pay=a.ek_pay,
                         en_cok_oran=a.en_cok_oran, tolerans=a.tolerans, zorla_tam=a.tam, onceki_sakla=not a.onceki_saklama, boyut=not a.boyut_kapali, arayuz_boyut=a.arayuz_boyut,
                         denetim=False if a.denetim == "yok" else a.denetim, bicim="ascii" if a.ascii else None, cekirdek=a.cekirdek, zaman_asimi=a.zaman_asimi,
                         gunluk=None if a.sessiz else (lambda s: print(s, file=sys.stderr, flush=True)))
            return _yaz(r, 0 if r["durum"] == "tamam" else 2)
        if a.komut == "yuzler":
            return _yaz(_yuzler(a.exe, a.step, a.cekirdek))
        if a.komut in ("fark", "bolge"):
            ye, yy = _yuzler(a.exe, a.eski, a.cekirdek), _yuzler(a.exe, a.yeni, a.cekirdek)
            if a.komut == "fark":
                ey = _kes.yama_haritasi(_cfg.oku(a.cfg_eski), ye) if a.cfg_eski else None
                yy_ = _kes.yama_haritasi(_cfg.oku(a.cfg_yeni), yy) if a.cfg_yeni else None
                return _yaz(_fark.yuz_farki(ye, yy, eski_yama=ey, yeni_yama=yy_, tolerans=a.tolerans))
            c_ = _cfg.oku(a.cfg)
            fk = _fark.yuz_farki(ye, yy, tolerans=a.tolerans)
            alan = [min(ye["bbox"][i], yy["bbox"][i]) for i in range(3)] + [max(ye["bbox"][i + 3], yy["bbox"][i + 3]) for i in range(3)]
            try:
                pl = _bolge.bolge_sec(fk["degisen_kutu"], alan, c_, eksenler=a.eksenler.split(",") if a.eksenler else None, k=a.k,
                                      ek_pay=a.ek_pay, en_cok_oran=a.en_cok_oran)
            except _bolge.BolgeReddi as e:
                return _yaz({"durum": "ret", "neden": str(e), "degisen_kutu": fk["degisen_kutu"]}, 2)
            return _yaz({"durum": "tamam", "plan": pl.sozluk(), "kesim_duzlemleri": pl.duzlemler(), "degisen_kutu": fk["degisen_kutu"],
                         "on_kosullar": _kes.on_kosullar(c_, yy)})
        if a.komut == "birlestir":
            from .birlestir import Arayuz, birlestir
            from .denetim import denetle
            ag = [polymesh.oku(x) for x in a.bolgeler]
            if a.arayuz:
                ar = []
                for x in a.arayuz:
                    ad, i, j = x.rsplit(":", 2)
                    ar.append(Arayuz(ad, int(i), int(j)))
            else:
                ar = [Arayuz(f"arayuz_{i + 1}", i, i + 1) for i in range(len(ag) - 1)]
            M, bilgi = birlestir(ag, ar, bicim="ascii" if a.ascii else None)
            bilgi.pop("arayuz_hucreleri", None)
            dn = denetle(M)
            if not dn["gecerli"]:
                return _yaz({"durum": "hata", "neden": dn["hatalar"], "birlestirme": bilgi}, 2)
            polymesh.yaz(a.cikis, M)
            return _yaz({"durum": "tamam", "cikis": str(Path(a.cikis).resolve()), "ag": M.ozet(), "birlestirme": bilgi, "denetim": dn})
        if a.komut == "denetle":
            from .denetim import denetle
            dn = denetle(polymesh.oku(a.vaka))
            return _yaz(dn, 0 if dn["gecerli"] else 2)
        if a.komut == "eslesme":
            from .denetim import eslesme_dogrula
            r = eslesme_dogrula(a.yeni, a.eski)
            return _yaz(r, 0 if r["gecerli"] else 2)
        if a.komut == "durum":
            dr = onbellek.durum_oku(a.durum)
            if dr is None:
                return _yaz({"durum": "yok", "dizin": str(Path(a.durum).resolve())}, 2)
            oz = {"durum": "tamam", "kip": dr.get("kip"), "cikis": dr.get("cikis"), "zaman": dr.get("zaman"), "plan": dr.get("plan"),
                  "bolgeler": [{"ad": k["ad"], "hucre": k.get("hucre"), "sure_s": k.get("sure_s")} for k in dr.get("bolgeler", [])],
                  "birlesik": dr.get("birlesik"), "hucre": dr.get("hucre")}
            return _yaz(oz)
    except (surec.SurecHatasi, _cfg.CfgHatasi, polymesh.PolyMeshHatasi, _kes.KesimHatasi, OSError, ValueError) as e:
        return _yaz({"durum": "hata", "neden": [str(e)]}, 2)
    return 2


if __name__ == "__main__":
    sys.exit(main())
