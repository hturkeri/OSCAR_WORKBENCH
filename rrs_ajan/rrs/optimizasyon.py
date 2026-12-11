"""Parametre optimizasyonu: Latin hiperküp başlangıç + RBF vekil model + diferansiyel evrim ile yeni nokta.

Problem dosyası (JSON):
{
  "degiskenler": [{"ad": "sec_angle", "alt": 50, "ust": 70, "kaynak": "kullanici:..."} ...],   # alt/üst yoksa ParamSpec
  "amac": {"metrik": "dp_req", "yon": "min"},
  "kisitlar": [{"metrik": "S_mw", "alt": 1.0, "ust": 1.6}, {"metrik": "req_all_ok", "alt": 1}],
  "degerlendirici": "analitik" | "cfd",
  "butce": 40, "baslangic_ornek": 12, "tohum": 1
}
Analitik değerlendirici Swirler Designer hesabı + kurallardır (saniyeler); `cfd` değerlendirici her aday için
ciz → ag → cfd (soğuk) → değerlendir zincirini çalıştırır (metrik adları `cfd_*`). Bütün adaylar ve sonuçları
`gecmis.json`'a, en iyi tasarım kaynağıyla `en_iyi/` altına yazılır.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import on_tasarim
from .kaynak import Defter
from .yollar import swirler_ice_aktar

CEZA = 1.0e3


def _sinirlar(problem: dict) -> tuple[list[str], np.ndarray, np.ndarray, list[str]]:
    _d, params, _ = swirler_ice_aktar()
    adlar, alt, ust, kay = [], [], [], []
    for d in problem["degiskenler"]:
        spec = params.SPEC_BY_KEY.get(d["ad"])
        if spec is None or spec.kind not in ("float", "int"):
            raise ValueError(f"optimize edilemez değişken: {d['ad']}")
        a = d.get("alt", spec.minimum)
        u = d.get("ust", spec.maximum)
        adlar.append(d["ad"])
        alt.append(float(a))
        ust.append(float(u))
        kay.append(d.get("kaynak") or ("hesap:swirler.params ParamSpec sınırları" if "alt" not in d else "kullanici:problem"))
    return adlar, np.array(alt), np.array(ust), kay


def analitik_degerlendirici(p0: dict, imalat: str):
    def f(x: dict) -> dict:
        q = dict(p0)
        q.update(x)
        try:
            r = on_tasarim.hesapla(q, imalat)
        except Exception as exc:  # geometri hesabı çökerse aday geçersiz
            return {"gecerli": False, "hata": str(exc)}
        m = {k: v for k, v in r["degerler"].items() if isinstance(v, (int, float))}
        m["kural_hata_sayisi"] = sum(1 for s in r["kurallar"] if s["ok"] is False and s["seviye"] == "hata")
        return {"gecerli": not r["hatalar"], "metrikler": m, "hatalar": r["hatalar"]}
    return f


def cfd_degerlendirici(p0: dict, ist: dict, calisma: Path):
    from . import ag, cfd, degerlendir, mitcad

    sayac = {"i": 0}

    def f(x: dict) -> dict:
        sayac["i"] += 1
        d = calisma / f"aday_{sayac['i']:03d}"
        q = dict(p0)
        q.update(x)
        r = mitcad.ciz(q, d / "cad")
        if r["durum"] != "tamam":
            return {"gecerli": False, "hata": f"ciz: {r['durum']}"}
        a = ag.ag_olustur(q, d / "cad", d / "ag")
        if a["durum"] != "tamam":
            return {"gecerli": False, "hata": f"ag: {a['durum']}"}
        v = cfd.vaka_kur(q, ist, a["vaka"], d / "cfd", r["sektor"], "soguk")
        if v["durum"] != "tamam":
            return {"gecerli": False, "hata": f"cfd: {v['durum']}"}
        c = cfd.calistir(v["vaka"])
        if c["durum"] != "tamam":
            return {"gecerli": False, "hata": f"cozucu: {c['durum']}"}
        s = degerlendir.degerlendir(v["vaka"], q, ist)
        m = dict(s["metrikler"])
        m.update({k: val for k, val in on_tasarim.hesapla(q, ist["imalat"])["degerler"].items()
                  if isinstance(val, (int, float))})
        return {"gecerli": True, "metrikler": m}
    return f


def _ceza(sonuc: dict, problem: dict) -> tuple[float, float]:
    """(amaç, kısıt ihlali toplamı normalize)."""
    if not sonuc.get("gecerli"):
        return float("nan"), CEZA
    m = sonuc["metrikler"]
    a = problem["amac"]
    f = m.get(a["metrik"], float("nan"))
    f = float(f) if a.get("yon", "min") == "min" else -float(f)
    ihlal = 0.0
    for k in problem.get("kisitlar", []):
        x = m.get(k["metrik"])
        if x is None or not math.isfinite(float(x)):
            ihlal += 1.0
            continue
        olcek = max(abs(k.get("ust", k.get("alt", 1.0)) or 1.0), 1e-9)
        if "alt" in k and x < k["alt"]:
            ihlal += (k["alt"] - x) / olcek
        if "ust" in k and x > k["ust"]:
            ihlal += (x - k["ust"]) / olcek
    return f, ihlal


def optimize(problem: dict, p0: dict, imalat: str, cikti, ist: dict | None = None) -> dict:
    from scipy.interpolate import RBFInterpolator
    from scipy.optimize import differential_evolution
    from scipy.stats import qmc

    cd = Path(cikti)
    cd.mkdir(parents=True, exist_ok=True)
    adlar, alt, ust, kay = _sinirlar(problem)
    _d, params, _ = swirler_ice_aktar()
    tamsayi = [params.SPEC_BY_KEY[a].kind == "int" for a in adlar]
    ondalik = [params.SPEC_BY_KEY[a].decimals for a in adlar]   # adaylar imal edilebilir çözünürlükte değerlendirilir
    deg = problem.get("degerlendirici", "analitik")
    if deg == "cfd":
        if ist is None:
            raise ValueError("cfd değerlendirici isterler ister")
        fn = cfd_degerlendirici(p0, ist, cd)
    else:
        fn = analitik_degerlendirici(p0, imalat)
    butce = int(problem.get("butce", 40))
    n0 = min(int(problem.get("baslangic_ornek", max(2 * len(adlar) + 2, 8))), butce)
    tohum = int(problem.get("tohum", 1))
    rng = np.random.default_rng(tohum)

    def x_sozluk(u):
        x = alt + np.asarray(u) * (ust - alt)
        return {a: (int(round(v)) if t else round(float(v), n)) for a, v, t, n in zip(adlar, x, tamsayi, ondalik)}

    gecmis = []
    U = qmc.LatinHypercube(d=len(adlar), seed=tohum).random(n0)
    # başlangıç tasarımı da değerlendirilir (varsa sınırlar içinde)
    u0 = np.array([(float(p0[a]) - lo) / (hi - lo) if hi > lo else 0.5 for a, lo, hi in zip(adlar, alt, ust)])
    if np.all((u0 >= 0) & (u0 <= 1)):
        U = np.vstack([u0, U[:-1]]) if n0 > 1 else u0[None, :]

    def degerlendir(u):
        x = x_sozluk(u)
        s = fn(x)
        f, h = _ceza(s, problem)
        kayit = {"i": len(gecmis) + 1, "x": x, "amac": f, "ihlal": h, "gecerli": bool(s.get("gecerli")),
                 "metrikler": {k: s.get("metrikler", {}).get(k) for k in
                               [problem["amac"]["metrik"]] + [k["metrik"] for k in problem.get("kisitlar", [])]},
                 "hata": s.get("hata")}
        gecmis.append(kayit)
        (cd / "gecmis.json").write_text(json.dumps(gecmis, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        return f, h

    Uall, J = [], []
    for u in U:
        f, h = degerlendir(u)
        Uall.append(u)
        J.append((f if math.isfinite(f) else 0.0) + CEZA * h)
    while len(gecmis) < butce:
        Xa, Ja = np.array(Uall), np.array(J)
        gecerli = Ja < CEZA * 10
        if gecerli.sum() < len(adlar) + 2:
            u = rng.random(len(adlar))
        else:
            olc = np.std(Ja[gecerli]) or 1.0
            model = RBFInterpolator(Xa[gecerli], (Ja[gecerli] - Ja[gecerli].min()) / olc, kernel="thin_plate_spline",
                                    smoothing=1e-8)
            dmin = 0.5 / max(len(Xa), 1) ** (1.0 / len(adlar))

            def vekil(u):
                d = np.min(np.linalg.norm(Xa - u, axis=1))
                return float(model(u[None, :])[0]) + (1.0 if d < dmin else 0.0)

            r = differential_evolution(vekil, [(0.0, 1.0)] * len(adlar), seed=int(rng.integers(1 << 30)), tol=1e-6,
                                       maxiter=200, polish=True)
            u = np.clip(r.x, 0, 1)
        f, h = degerlendir(u)
        Uall.append(u)
        J.append((f if math.isfinite(f) else 0.0) + CEZA * h)
    uygun = [g for g in gecmis if g["gecerli"] and g["ihlal"] <= 1e-9]
    en_iyi = min(uygun, key=lambda g: g["amac"]) if uygun else min(gecmis, key=lambda g: (g["ihlal"], g["amac"]))
    q = dict(p0)
    q.update(en_iyi["x"])
    ed = cd / "en_iyi"
    ed.mkdir(exist_ok=True)
    on_tasarim.tasarim_kaydet(ed / "tasarim.json", q, meta={"uretici": "rrs optimize", "aday": en_iyi["i"]})
    df = Defter("optimizasyon")
    for a, k in zip(adlar, kay):
        i = adlar.index(a)
        df.ekle(f"opt.sinir.{a}", [float(alt[i]), float(ust[i])], "", k)
        df.ekle(f"param.{a}", q[a], "", f"optimizasyon:{cd.name}/aday_{en_iyi['i']}")
    for k, v in en_iyi["metrikler"].items():
        if isinstance(v, (int, float)):
            df.ekle(f"opt.metrik.{k}", v, "", f"optimizasyon:{cd.name}/gecmis.json#{en_iyi['i']}")
    df.kaydet(ed / "defter.json")
    return {"durum": "tamam" if uygun else "uygun_aday_yok", "degerlendirme_sayisi": len(gecmis),
            "en_iyi": en_iyi, "tasarim": str(ed / "tasarim.json"), "gecmis": str(cd / "gecmis.json")}
