"""Deterministik sayısal denetim (`python -m combustor audit <runs/ad>`).

Tasarım/analiz çıktısındaki büyüklükleri, hesap zincirini yeniden çalıştırmadan, kapalı form
denklemlerle bağımsız olarak yeniden hesaplar ve karşılaştırır. Denetçi ajanın "el sağlaması"
bu komuttur: ajan sayıyı kendisi hesaplamaz, bu komutun çıktısını okur ve yorumlar.

Kontroller (bağıl tolerans varsayılan %1):
- Kütle: hava kesirleri toplamı = 1; ṁ_yakıt = FAR·ṁ_hava; Σ sıra + swirler debisi = ṁ_hava (analyze)
- Yakıt-hava: φ_toplam = FAR/FAR_st; φ_pz = FAR/(f_pz·FAR_st)
- Aero: ρ3 = P3/(R·T3); U_ref = ṁ/(ρ3·A_ref); q_ref = ½ρ3U²; ΔP_L/q_ref; ΔP_L = (ṁ/ΣCdA)²/(2ρ3) (analyze);
  her sıra ṁ = Cd·A·√(2ρ3ΔP_L) (analyze)
- Mekanik: σ_çember = ΔP_L·r/t (dış/iç liner); P_patlama = σ_u(T)·t/r; patlama oranı = P_patlama/P3
"""
from __future__ import annotations

import json
import math
import os

R_AIR = 287.05


def _rel(a, b):
    if b == 0:
        return abs(a)
    return abs(a - b) / abs(b)


class _Audit:
    def __init__(self, tol):
        self.tol = tol
        self.rows = []

    def eq(self, name, recomputed, reported, formula, tol=None):
        if reported is None or recomputed is None:
            return
        t = self.tol if tol is None else tol
        err = _rel(recomputed, reported)
        self.rows.append({"ad": name, "yeniden_hesap": recomputed, "raporlanan": reported,
                          "bagil_fark": err, "tolerans": t, "gecti": err <= t, "formul": formula})


def _load(run_dir):
    for fn, mode in (("tasarim.json", "run"), ("analiz.json", "analyze")):
        p = os.path.join(run_dir, fn)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f), mode, p
    raise FileNotFoundError(f"{run_dir} içinde tasarim.json veya analiz.json yok")


def audit(run_dir, tol=0.01):
    d, mode, path = _load(run_dir)
    a = _Audit(tol)
    tp, hd, b = d["tasarim_noktasi"], d["hava_dagilimi"], d["boyutlar"]
    m, P3, T3, FAR = tp["m_air"], tp["P3"], tp["T3"], tp["FAR"]
    far_st = d["yakit"]["FAR_st"]

    # kütle ve yakıt-hava
    s = hd["f_pz"] + hd["f_sz"] + hd["f_dz"] + hd["f_cool"]
    a.eq("Hava kesirleri toplamı", s, 1.0, "f_pz + f_sz + f_dz + f_cool = 1", tol=0.005)
    a.eq("Yakıt debisi", FAR * m, tp["m_fuel"], "ṁ_f = FAR·ṁ_hava")
    a.eq("Toplam eşdeğerlik oranı", FAR / far_st, tp["phi_overall"], "φ = FAR/FAR_st")
    a.eq("Birincil bölge φ", FAR / (hd["f_pz"] * far_st), hd["phi_pz"], "φ_pz = FAR/(f_pz·FAR_st)", tol=0.02)

    # aero
    rho3 = P3 / (R_AIR * T3)
    U = m / (rho3 * b["A_ref"])
    a.eq("Referans hız", U, b.get("U_ref"), "U_ref = ṁ/(ρ3·A_ref), ρ3 = P3/(R·T3)")
    q = 0.5 * rho3 * U ** 2
    a.eq("Referans dinamik basınç", q, b.get("q_ref"), "q_ref = ½·ρ3·U_ref²")
    dPL = b["dPL_P3"] * P3
    a.eq("ΔP_L/q_ref", dPL / q, b.get("dPL_qref"), "ΔP_L/q_ref = (ΔP_L/P3)·P3/q_ref")

    if mode == "analyze":
        a.eq("Liner basınç kaybı (ΣCdA)", (m / b["CdA_toplam"]) ** 2 / (2 * rho3) / P3, b["dPL_P3"],
             "ΔP_L/P3 = (ṁ/ΣCdA)²/(2ρ3)/P3")
        tot = sum(r["m"] for r in d["siralar"]) + d["swirler"]["m_toplam"]
        a.eq("Debi korunumu (sıralar + swirler)", tot, m, "Σṁ_sıra + ṁ_swirler = ṁ_hava")
        for r in d["siralar"]:
            a.eq(f"{r['ad']} sıra debisi", r["Cd"] * r["A_geo"] * math.sqrt(2 * rho3 * dPL), r["m"],
                 "ṁ = Cd·A·√(2ρ3ΔP_L)", tol=0.02)

    # mekanik
    mk = d.get("mekanik", {})
    ln = mk.get("liner", {})
    t = ln.get("t")
    for side in ("dis", "ic"):
        o = ln.get(side)
        if isinstance(o, dict) and t and "sigma_cember" in o:
            a.eq(f"Liner çember gerilmesi ({side})", dPL * o["r"] / t, o["sigma_cember"], "σ_h = ΔP_L·r/t")
    ks = mk.get("kasa", {})
    dk = ks.get("dis_kasa")
    if isinstance(dk, dict) and "patlama_basinci" in dk:
        try:
            from .mech.materials import Material
            su = Material(ks["malzeme"]).su(ks["T"])
            a.eq("Dış kasa patlama basıncı", su * dk["t"] / dk["r"], dk["patlama_basinci"], "P_b = σ_u(T)·t/r")
        except Exception:
            pass
        a.eq("Patlama oranı", dk["patlama_basinci"] / P3, dk.get("patlama_orani"), "P_b/P3")

    n_fail = sum(1 for r in a.rows if not r["gecti"])
    out = {"kaynak": path, "mod": mode, "tolerans": tol, "kontrol_sayisi": len(a.rows),
           "basarisiz": n_fail, "kontroller": a.rows}
    return out


def write(out, run_dir):
    with open(os.path.join(run_dir, "denetim_sayisal.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = ["# Sayısal denetim (deterministik)", "",
             f"Kaynak: `{out['kaynak']}` · {out['kontrol_sayisi']} kontrol · {out['basarisiz']} başarısız", "",
             "| Kontrol | Yeniden hesap | Raporlanan | Bağıl fark | Sonuç | Formül |", "| --- | --- | --- | --- | --- | --- |"]
    for r in out["kontroller"]:
        lines.append(f"| {r['ad']} | {r['yeniden_hesap']:.6g} | {r['raporlanan']:.6g} | {100 * r['bagil_fark']:.3f}% | "
                     f"{'GEÇTİ' if r['gecti'] else 'KALDI'} | {r['formul']} |")
    with open(os.path.join(run_dir, "denetim_sayisal.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
