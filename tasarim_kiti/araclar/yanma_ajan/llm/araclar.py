"""LLM'in çağıracağı hesap araçları: `combustor` paketinin ince sarmalayıcıları.

Her araç: ad, açıklama, JSON şema (OpenAI/Qwen "function" biçimi) ve Python uygulaması.
Tüm birimler SI. Sayıların tamamı combustor paketinden gelir; burada hesap yapılmaz.
"""
from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from combustor import pipeline, thermo  # noqa: E402
from combustor.aero import holes, sizing  # noqa: E402
from combustor.common import corr  # noqa: E402
from combustor.mech import structural  # noqa: E402

ORNEK_ISTER = KOK / "requirements" / "ornek_annular_turbofan.json"


def _yakit(hc_orani=1.92, lhv=43.2e6):
    return thermo.Fuel(hc_ratio=hc_orani, lhv=lhv)


def _yuvarla(x, n=5):
    if isinstance(x, float):
        return float(f"{x:.{n}g}")
    return x


def _kontrol_ayrinti(d, n=12):
    """Geçmeyen kontroller (hata + uyarı): [ad, değer, sınır, birim, önem]; kök neden kanıtı için."""
    out = []
    for c in d.get("kontroller", []):
        if not c.get("gecti", True):
            dg, lm = c.get("deger"), c.get("limit")
            out.append([c.get("ad"), _yuvarla(dg, 4) if isinstance(dg, (int, float)) else dg,
                        _yuvarla(lm, 4) if isinstance(lm, (int, float)) else lm, c.get("birim"), c.get("onem")])
    return out[:n]


def stokiyometrik_far(hc_orani: float = 1.92):
    return {"FAR_st": _yuvarla(_yakit(hc_orani).far_stoich)}


def alev_sicakligi(FAR: float, T3_K: float, verim: float = 1.0, P3_Pa: float | None = None):
    f = _yakit()
    out = {"T_ayrismasiz_K": _yuvarla(thermo.flame_temperature(f, FAR, T3_K, verim)),
           "phi": _yuvarla(FAR / f.far_stoich)}
    if P3_Pa:
        out["T_denge_K"] = _yuvarla(thermo.flame_temperature_eq(f, FAR, T3_K, P3_Pa))
    return out


def far_hesapla(T4_K: float, T3_K: float, verim: float = 1.0):
    f = _yakit()
    far = thermo.far_for_temperature(f, T4_K, T3_K, verim)
    return {"FAR": _yuvarla(far), "phi_toplam": _yuvarla(far / f.far_stoich)}


def referans_alani(m_hava_kg_s: float, T3_K: float, P3_Pa: float, dP34_P3: float, PLF: float):
    A = sizing.reference_area_aero(m_hava_kg_s, T3_K, P3_Pa, dP34_P3, PLF)
    return {"A_ref_m2": _yuvarla(A)}


def theta_parametresi(P3_Pa: float, A_ref_m2: float, D_ref_m: float, T3_K: float, m_hava_kg_s: float,
                      phi_pz: float):
    th = sizing.theta_param(P3_Pa, A_ref_m2, D_ref_m, T3_K, m_hava_kg_s, phi_pz)
    return {"theta": _yuvarla(th), "b": _yuvarla(sizing.theta_b(phi_pz))}


def hava_dagilimi(FAR: float, phi_birincil: float, phi_ikincil: float, f_sogutma: float,
                  kubbe_orani: float = 0.5):
    op = {"FAR": FAR}
    opts = {"phi_primary": phi_birincil, "phi_secondary": phi_ikincil,
            "dome_air_fraction_of_primary": kubbe_orani}
    s = sizing.air_split(_yakit(), op, opts, f_sogutma)
    return {k: _yuvarla(s[k]) for k in ("f_pz", "f_dome_swirler", "f_primary_jets", "f_sz", "f_dz", "f_cool")} | \
        {"uyarilar": s["uyarilar"]}


def swirler_boyutu(m_swirler_kg_s: float, P3_Pa: float, T3_K: float, dP_Pa: float,
                   kanat_acisi_deg: float = 45.0, gobek_orani: float = 0.5):
    rho3 = thermo.rho(P3_Pa, T3_K)
    s = holes.swirler(m_swirler_kg_s, rho3, dP_Pa,
                      {"swirler_vane_angle_deg": kanat_acisi_deg, "swirler_hub_ratio": gobek_orani})
    return {"A_etkin_m2": _yuvarla(s["A_etkin"]), "D_dis_m": _yuvarla(s["D_dis"]),
            "D_gobek_m": _yuvarla(s["D_gobek"]), "swirl_sayisi": _yuvarla(s["swirl_sayisi"])}


def delik_cd(dPL_bolu_q_anulus: float, alfa: float, dalmis: bool = False):
    K = 1 + dPL_bolu_q_anulus
    cd = holes.kaddah_cd(K, alfa, dalmis)
    out = {"K": _yuvarla(K), "Cd": _yuvarla(cd)}
    if K <= 1 or 4 * K**2 - K * (2 - alfa) ** 2 <= 0:
        out["uyari"] = "korelasyon geçersiz bölgede; Cd=0.6 varsayıldı"
    elif cd >= 0.95:
        out["uyari"] = "Cd üst sınır 0.95'e kırpıldı"
    return out


def burkulma_basinci(E_Pa: float, nu: float, t_m: float, D_m: float, L_m: float):
    p, ps, pl = structural.pcr_external(E_Pa, nu, t_m, D_m, L_m)
    return {"p_kritik_Pa": _yuvarla(p), "p_kisa_Pa": _yuvarla(ps), "p_uzun_Pa": _yuvarla(pl)}


def pattern_factor(L_bolu_D: float, dPL_bolu_qref: float, A: float | None = None):
    A = A if A is not None else corr("pattern_factor")["A"]["annular"]
    return {"PF": _yuvarla(sizing.pattern_factor(L_bolu_D, dPL_bolu_qref, A)), "A": A}


def yanma_odasi_tasarla(m_hava_kg_s: float, P3_Pa: float, T3_K: float, T4_K: float, dP34_P3: float = 0.055,
                        liner_malzemesi: str = "Haynes230", sogutma: str = "effusion"):
    """Örnek turbofan isterlerinin tasarım noktası değiştirilerek uçtan uca 1D annular tasarım. Zarf yarıçap/boy
    değerleri ve tasarım dışı debiler örnek isterin debisine göre sqrt(m/m_ref) ile ölçeklenir (varsayım, çıktıda);
    ölçeklenmezse küçük motorda turbofan zarfı ve tasarım dışı noktaları A_ref'i on kat büyütür."""
    req = copy.deepcopy(json.loads(ORNEK_ISTER.read_text(encoding="utf-8")))
    m_ref = req["design_point"]["m_air_kg_s"]
    olcek = math.sqrt(m_hava_kg_s / m_ref)
    z = req["envelope"]
    for k in ("compressor_exit", "turbine_inlet"):
        z[k] = {a: v * olcek for a, v in z[k].items()}
    for k in ("r_casing_outer_max_m", "r_casing_inner_min_m", "length_max_m"):
        z[k] *= olcek
    for od in req.get("off_design_points", []):
        od["m_air_kg_s"] *= m_hava_kg_s / m_ref
    dp = req["design_point"]
    dp.update({"m_air_kg_s": m_hava_kg_s, "P3_Pa": P3_Pa, "T3_K": T3_K, "T4_K": T4_K, "dP34_over_P3": dP34_P3})
    req["materials"]["liner"] = liner_malzemesi
    req["design_options"]["cooling_type"] = sogutma
    d = pipeline.design(req)
    b, h, w = d["boyutlar"], d["hava_dagilimi"], d["duvar"]
    return {
        "FAR": _yuvarla(d["tasarim_noktasi"]["FAR"]),
        "A_ref_m2": _yuvarla(b["A_ref"]), "A_ref_yoneten": b.get("A_ref_yoneten"), "D_ref_m": _yuvarla(b["D_ref"]),
        "H_liner_m": _yuvarla(b["H_liner"]), "L_liner_m": _yuvarla(b["L_liner"]),
        "theta": _yuvarla(b["theta"]), "pattern_factor": _yuvarla(b["pattern_factor"]),
        "dPL_P3": _yuvarla(b["dPL_P3"]),
        "f_pz": _yuvarla(h["f_pz"]), "f_sz": _yuvarla(h["f_sz"]), "f_dz": _yuvarla(h["f_dz"]),
        "f_sogutma": _yuvarla(h["f_cool"]),
        "T_metal_max_K": _yuvarla(w["T_metal_max"]),
        "liner_kalinligi_m": d["ister"]["design_options"]["liner_thickness_m"],
        "kontrol_sayisi": d["ozet"]["kontrol_sayisi"],
        "basarisiz_kontroller": [c if isinstance(c, str) else c.get("ad") for c in d["ozet"]["basarisiz"]],
        "uyarilar": d["ozet"]["uyarilar"], "kontrol_ayrinti": _kontrol_ayrinti(d),
        "varsayimlar": [f"zarf ve tasarım dışı debiler örnek turbofan isterinden sqrt(m/{m_ref:g}) = {olcek:.4g} "
                        "ile ölçeklendi", "yakıt Jet-A; hava dağılımı, soğutma ve PF sabitleri örnek isterden",
                        "mevcut AeroJET-CC-R02 geometrisi için bu araç değil aerojet_ister_analiz kullanılır"],
    }


AEROJET_ISTER = KOK / "requirements" / "aerojet_cc_r02.json"
MODELLER = KOK / "models"
ISTER_ALANLARI = {"m_air_kg_s", "P3_Pa", "T3_K", "T4_K", "dP_liner_over_P3_target", "dP34_over_P3",
                  "combustion_efficiency"}


def _ister(degisiklikler: dict):
    req = json.loads(AEROJET_ISTER.read_text(encoding="utf-8"))
    for k, v in (degisiklikler or {}).items():
        alan = k.split(".")[-1]
        if alan not in ISTER_ALANLARI:
            raise ValueError(f"desteklenmeyen ister: {k} (izinli: {sorted(ISTER_ALANLARI)})")
        req["design_point"][alan] = float(v)
    return req


def _analiz_ozeti(d):
    g, h, p = d["boyutlar"], d["hava_dagilimi"], d["performans"][0]
    return {"tasarim_noktasi": {k: p[k] for k in ("m_air", "P3", "T3", "T4", "FAR", "m_fuel")},
            "dPL_P3": round(g["dPL_P3"], 4), "hedef_dPL_P3": d["ister"]["design_point"].get("dP_liner_over_P3_target"),
            "phi_pz": round(h["phi_pz"], 3), "PF": round(g["pattern_factor"], 3), "theta": g["theta"],
            "T_pz_K": round(p["T_pz"], 1), "verim": p["verim"], "EI_CO": round(p["EI_CO"], 1),
            "LBO_payi": round(p["LBO_payi"], 2), "T_metal_max_K": round(d["duvar"]["T_metal_max"], 1),
            "basarisiz": d["ozet"]["basarisiz"], "uyarilar": d["ozet"]["uyarilar"][:8],
            "delikler_mm": {r["ad"]: r["d_mm"] for r in d["siralar"]},
            "kontrol_ayrinti": _kontrol_ayrinti(d)}


def aerojet_ister_analiz(degisiklikler: dict | None = None):
    from combustor import analyze as an
    req = _ister(degisiklikler)
    return _analiz_ozeti(an.analyze(req, str(KOK / req["geometry_source"]["mitcad"])))


REVIZYON_KLASORU = MODELLER  # eğitim verisi üretilirken geçici klasöre çevrilir


def aerojet_revizyon(degisiklikler: dict, revizyon: str):
    from combustor import analyze as an
    if not revizyon.upper().startswith("R") or not revizyon[1:].isdigit():
        raise ValueError("revizyon 'R04' biçiminde olmalı")
    cikti = Path(REVIZYON_KLASORU) / f"AeroJET-CC-{revizyon.upper()}.mitcad"
    if cikti.exists():
        return {"hata": f"{cikti.name} zaten var; yeni bir revizyon numarası ver (üzerine yazılmaz)"}
    req = _ister(degisiklikler)
    t = an.tune(req, str(KOK / req["geometry_source"]["mitcad"]), str(cikti))
    son = _analiz_ozeti(an.analyze(req, str(cikti)))
    return {"cikti": str(cikti), "degisen_delikler": {k: [v["once"], v["sonra"]] for k, v in t["degisiklikler"].items()},
            "olcek_birincil": round(t["olcek_birincil"], 3), "olcek_genel": round(t["olcek_genel"], 3),
            "once": {k: round(v, 4) for k, v in t["once"].items()}, "sonra_analiz": son}


def delik_siralari(model: str = "R02"):
    """Modeldeki delik sıraları: x, θ (ilk deliğin açısı), çap, adet, adım."""
    from combustor.geometry import mitcad_io as io
    y = Path(model) if model.endswith(".mitcad") else Path(REVIZYON_KLASORU) / f"AeroJET-CC-{model.upper()}.mitcad"
    if not y.exists():
        y = MODELLER / y.name
    rows = io.hole_rows(io.read(y))
    return {"model": y.name, "siralar": [[r["ad"], r["duvar"], r["x_mm"], round(r["faz_deg"], 4), r["d_mm"], r["N"],
                                          round(360 / r["N"], 4)] for r in rows],
            "sutunlar": "[ad, duvar, x_mm, theta_deg, d_mm, N, adım_deg]"}


def delik_kaydir(hareketler: dict, revizyon: str, model: str = "R02"):
    """Delik sıralarını eksenel/çevresel kaydırır, yeni revizyon yazar, 1D analizle yeniden değerlendirir."""
    from combustor import analyze as an
    from combustor.geometry import mitcad_io as io
    if not revizyon.upper().startswith("R") or not revizyon[1:].isdigit():
        raise ValueError("revizyon 'R04' biçiminde olmalı")
    kaynak = Path(model) if model.endswith(".mitcad") else Path(REVIZYON_KLASORU) / f"AeroJET-CC-{model.upper()}.mitcad"
    if not kaynak.exists():
        kaynak = MODELLER / kaynak.name
    cikti = Path(REVIZYON_KLASORU) / f"AeroJET-CC-{revizyon.upper()}.mitcad"
    if cikti.exists():
        return {"hata": f"{cikti.name} zaten var; yeni bir revizyon numarası ver (üzerine yazılmaz)"}
    r = io.move_rows(io.read(kaynak), hareketler, cikti, note=f"delik_kaydir {hareketler}")
    req = _ister({})
    son = _analiz_ozeti(an.analyze(req, str(cikti)))
    return {"cikti": str(cikti), "kaynak": kaynak.name,
            "siralar": {k: {"x_mm": [round(v["x_mm"][0], 3), round(v["x_mm"][1], 3)],
                            "theta_deg": [round(v["theta_deg"][0], 4), round(v["theta_deg"][1], 4)],
                            "adim_deg": round(v["adim_deg"], 4), **({"cakisma_mm": v["cakisma"]} if "cakisma" in v else {})}
                        for k, v in r["siralar"].items()},
            "uyarilar": r["uyarilar"], "sonra_analiz": son,
            "sonraki_adim": "MitCad'de aç (mitcad_ac), yeniden hesaplandığını ve kuralları denetle, kesiti çiz, sonra ağ"}


def delik_alanlari(model: str = "R02", x_birincil_mm: float = 40.5, x_ikincil_mm: float = 52.0,
                   d_sogutma_mm: float = 2.0, bastirilmis_dahil: bool = False, n_sektor: int = 8):
    """Liner delik sıralarının geometrik alanı (N·π·d²/4), rol ataması ve rol payları. Dosya yazmaz."""
    from combustor.geometry import mitcad_io as io
    y = Path(model) if model.endswith(".mitcad") else Path(REVIZYON_KLASORU) / f"AeroJET-CC-{model.upper()}.mitcad"
    if not y.exists():
        y = MODELLER / y.name
    bos = lambda: {"birincil": 0.0, "ikincil": 0.0, "seyreltme": 0.0, "sogutma": 0.0}
    satir, notlar, model_rol, liste_rol = [], [], bos(), bos()
    for r in io.hole_rows(io.read(y)):
        if r["d_mm"] <= d_sogutma_mm:
            rol = "sogutma"
        elif r["x_mm"] <= x_birincil_mm:
            rol = "birincil"
        elif r["x_mm"] <= x_ikincil_mm:
            rol = "ikincil"
        else:
            rol = "seyreltme"
        alan = r["N"] * math.pi * r["d_mm"] ** 2 / 4
        modelde = not r["desen_bastirilmis"]
        if r["desen_bastirilmis"]:
            notlar.append(f"{r['ad']} deseni modelde bastırılmış (modelde 1 delik); ana toplamdan çıkarıldı"
                          + (", yayınlanmış liste toplamında var" if bastirilmis_dahil else ""))
        if abs(r["d_mm"] - d_sogutma_mm) < 1e-9:
            notlar.append(f"{r['ad']} çapı soğutma eşiğinde (d = {r['d_mm']} mm, kural ≤ → soğutma)")
        liste_rol[rol] += alan
        if modelde:
            model_rol[rol] += alan
        satir.append({"ad": r["ad"], "x_mm": r["x_mm"], "d_mm": r["d_mm"], "N": r["N"], "rol": rol,
                      "alan_mm2": round(alan, 2), "modelde_var": modelde})
    toplam, liste = sum(model_rol.values()), sum(liste_rol.values())
    out = {"model": y.name, "siralar": satir,
           "ana_sonuc": "Modeldeki fiili geometri (bastırılmış CAD desenleri hariç).",
           "toplam_alan_mm2": round(toplam, 2),
           "sektor_basina_mm2": round(toplam / n_sektor, 2),
           "rol_alanlari_mm2": {k: round(v, 2) for k, v in model_rol.items()},
           "rol_paylari": {k: round(v / toplam, 4) for k, v in model_rol.items()} if toplam else {}}
    if bastirilmis_dahil and round(liste, 2) != round(toplam, 2):
        notlar.insert(0, "UYARI: yayınlanmış delik listesi modelde bulunmayan (bastırılmış) desenleri içeriyor; "
                         "ana sonuç modeldeki fiili geometridir, liste toplamı yalnız ikincil bilgidir.")
        out["ikincil_yayinlanmis_liste"] = {
            "toplam_alan_mm2": round(liste, 2), "sektor_basina_mm2": round(liste / n_sektor, 2),
            "rol_paylari": {k: round(v / liste, 4) for k, v in liste_rol.items()}}
    out.update({
            "kural": f"d ≤ {d_sogutma_mm} soğutma; x ≤ {x_birincil_mm} birincil; x ≤ {x_ikincil_mm} ikincil; kalan seyreltme",
            "notlar": notlar,
            "uyari": "Geometrik alan payıdır, hava debisi payı değildir (Cd, annulus basıncı, swirler/dome havası yok)."})
    return out


def delik_esdeger(N_eski: int = None, d_eski_mm: float = None, N_yeni: int = None, R_mm: float = None, n_sektor: int = 8,
                  kopru_min_bolu_d: float = 1.0, kopru_min_mm: float = 3.0, sira: str = None, model: str = "R02"):
    """Delik sayısı değişince toplam alanı koruyan çap, çevresel adım, köprü (ligament) ve sektör periyodikliği.
    Eş alan çapı yalnız N ve d ister; R_mm yalnız adım/köprü içindir. `sira` (ör. OL3) verilirse eksik N_eski,
    d_eski_mm ve R_mm modelden (FT_r_OL / FT_r_IL) alınır. R yoksa çap yine verilir, köprü atlanır. Dosya yazmaz."""
    notlar = []
    if N_yeni is None:
        raise ValueError("N_yeni gerekli")
    if sira:
        from combustor.geometry import mitcad_io as io
        y = Path(model) if model.endswith(".mitcad") else Path(REVIZYON_KLASORU) / f"AeroJET-CC-{model.upper()}.mitcad"
        if not y.exists():
            y = MODELLER / y.name
        m = io.read(y)
        satir = next((r for r in io.hole_rows(m) if r["ad"].upper() == sira.upper()), None)
        if satir is None:
            raise ValueError(f"{sira} sırası {y.name} modelinde yok")
        N_eski = N_eski or satir["N"]
        d_eski_mm = d_eski_mm or satir["d_mm"]
        if R_mm is None:
            anahtar = "FT_r_OL" if satir["duvar"] == "dis" else "FT_r_IL"
            R_mm = m["params"].get(anahtar)
            if R_mm:
                notlar.append(f"R_mm modelden: {anahtar} = {R_mm} mm (sabit liner yarıçapı; konik bölgede gerçek yarıçap farklı olabilir)")
    if N_eski is None or d_eski_mm is None:
        raise ValueError("N_eski ve d_eski_mm gerekli (ya da sira ile modelden alınır)")
    if min(N_eski, N_yeni) <= 0 or d_eski_mm <= 0 or n_sektor <= 0 or (R_mm is not None and R_mm <= 0):
        raise ValueError("N, d, R ve n_sektor pozitif olmalı")
    if R_mm is None:
        notlar.append("R_mm verilmedi: eş alan çapı hesaplandı, adım ve köprü hesaplanmadı")

    def bir(N):
        d = d_eski_mm * math.sqrt(N_eski / N)
        r = {"N": N, "d_mm": round(d, 4), "N_bolu_sektor": round(N / n_sektor, 4), "periyodik": N % n_sektor == 0}
        if R_mm is not None:
            adim = 2 * math.pi * R_mm / N
            b = adim - d
            r.update({"adim_mm": round(adim, 4), "kopru_mm": round(b, 4), "kopru_bolu_d": round(b / d, 4),
                      "kopru_kurali_saglanir": b >= kopru_min_bolu_d * d and b >= kopru_min_mm})
        return r

    out = {"eski": bir(N_eski), "yeni": bir(N_yeni), "notlar": notlar,
           "kural": f"köprü ≥ {kopru_min_bolu_d}·d ve ≥ {kopru_min_mm} mm; N, {n_sektor} sektörün katı olmalı"}
    if N_yeni % n_sektor:
        alt = (N_yeni // n_sektor) * n_sektor
        out["periyodik_secenekler"] = [bir(n) for n in (alt, alt + n_sektor) if n > 0]
    out["uyari"] = "Eş alan eş debi demek değildir: Cd ve jet nüfuzu çapla değişir; analyze ile doğrula."
    return out


def yakit_hava_orani(m_yakit_kg_s: float, m_hava_kg_s: float, hc_orani: float = 1.92,
                     lbo_far: float | None = None, birincil_pay: float | None = None):
    """Anlık/genel FAR, φ ve verilirse LBO FAR'ına oran ile birincil bölge φ'si. Dosya yazmaz."""
    if m_hava_kg_s <= 0 or m_yakit_kg_s < 0:
        raise ValueError("hava debisi pozitif, yakıt debisi negatif olmamalı")
    far = m_yakit_kg_s / m_hava_kg_s
    fst = _yakit(hc_orani).far_stoich
    out = {"FAR": _yuvarla(far), "FAR_st": _yuvarla(fst), "phi": _yuvarla(far / fst)}
    if lbo_far:
        out["FAR_bolu_LBO"] = _yuvarla(far / lbo_far)
        out["LBO_altinda"] = far < lbo_far
    if birincil_pay:
        out["phi_pz"] = _yuvarla(far / (birincil_pay * fst))
    return out


TERS_AKIS_ISTER = KOK / "requirements" / "ornek_turbosaft_ters_akis.json"
TERS_AKIS_REF_DEBI = 1.8  # örnek isterin tasarım debisi, kg/s (zarf ölçeklemesinin referansı)


def ters_akis_donus(r_mean_m: float, H_m: float, L_m: float, H_t_m: float, R_c_m: float,
                    m_gaz_kg_s: float | None = None, T4_K: float | None = None, P4_Pa: float | None = None,
                    H_t_cikis_m: float | None = None):
    """Ters akışlı odanın 180° dönüş kanalı: hacim, sıcak yüzey, S/V, kayıp katsayısı ve ΔP."""
    from combustor.geometry.reverse_flow import reverse_flow
    r = reverse_flow(r_mean_m, H_m, L_m, H_t_m, R_c_m, H_t_exit=H_t_cikis_m, m_gas=m_gaz_kg_s, T4=T4_K, P4=P4_Pa)
    d, t = r["donus_kanali"], r["toplam"]
    out = {"Rc_bolu_Ht": _yuvarla(d["Rc_bolu_Ht"]), "alan_orani": _yuvarla(d["alan_orani"]),
           "K_kayip": _yuvarla(d["K_kayip"]), "donus_hacmi_m3": _yuvarla(d["hacim_m3"]),
           "donus_yuzeyi_m2": _yuvarla(d["sicak_yuzey_m2"]), "toplam_hacim_m3": _yuvarla(t["hacim_m3"]),
           "toplam_yuzey_m2": _yuvarla(t["sicak_yuzey_m2"]), "S_bolu_V_1_m": _yuvarla(t["S_bolu_V_1_m"]),
           "donus_yuzey_payi": _yuvarla(t["donus_yuzey_payi"]), "eksenel_boy_m": _yuvarla(t["eksenel_boy_m"]),
           "uyarilar": r["uyarilar"]}
    if "dP_Pa" in d:
        out.update({"U_giris_m_s": _yuvarla(d["U_giris_m_s"]), "dP_Pa": _yuvarla(d["dP_Pa"]),
                    "dP_bolu_P4": _yuvarla(d["dP_bolu_P4"])})
    return out


def ters_akis_tasarla(m_hava_kg_s: float, P3_Pa: float, T3_K: float, T4_K: float, dP34_P3: float = 0.05,
                      Rc_bolu_Ht: float = 1.5, Ht_bolu_H: float = 0.8, liner_malzemesi: str = "Haynes230"):
    """Turboşaft ters akışlı annular oda: örnek turboşaft isterinin tasarım noktası değiştirilerek 1D sentez
    (liner) + dönüş kanalı. Zarf yarıçap/boy değerleri debi oranının kareköküyle ölçeklenir (varsayım, çıktıda)."""
    req = copy.deepcopy(json.loads(TERS_AKIS_ISTER.read_text(encoding="utf-8")))
    olcek = math.sqrt(m_hava_kg_s / TERS_AKIS_REF_DEBI)
    z = req["envelope"]
    for k in ("compressor_exit", "turbine_inlet"):
        z[k] = {a: v * olcek for a, v in z[k].items()}
    for k in ("r_casing_outer_max_m", "r_casing_inner_min_m", "length_max_m"):
        z[k] *= olcek
    req["design_point"].update({"m_air_kg_s": m_hava_kg_s, "P3_Pa": P3_Pa, "T3_K": T3_K, "T4_K": T4_K,
                                "dP34_over_P3": dP34_P3})
    for od in req.get("off_design_points", []):  # tasarım dışı debiler de aynı oranla ölçeklenir
        od["m_air_kg_s"] *= m_hava_kg_s / TERS_AKIS_REF_DEBI
    req["materials"]["liner"] = liner_malzemesi
    d = pipeline.design(req)
    b, h, w, p = d["boyutlar"], d["hava_dagilimi"], d["duvar"], d["performans"][0]
    H_t = Ht_bolu_H * b["H_liner"]
    don = ters_akis_donus(b["r_mean"], b["H_liner"], b["L_liner"], H_t, Rc_bolu_Ht * H_t,
                          m_gaz_kg_s=p["m_air"] + p["m_fuel"], T4_K=T4_K, P4_Pa=P3_Pa * (1 - dP34_P3))
    return {
        "FAR": _yuvarla(p["FAR"]), "A_ref_m2": _yuvarla(b["A_ref"]), "r_mean_m": _yuvarla(b["r_mean"]),
        "H_liner_m": _yuvarla(b["H_liner"]), "L_liner_m": _yuvarla(b["L_liner"]), "theta": _yuvarla(b["theta"]),
        "A_ref_yoneten": b.get("A_ref_yoneten"), "pattern_factor": _yuvarla(b["pattern_factor"]),
        "dPL_P3": _yuvarla(b["dPL_P3"]), "phi_pz": _yuvarla(h["phi_pz"]), "f_pz": _yuvarla(h["f_pz"]),
        "f_dz": _yuvarla(h["f_dz"]), "f_sogutma": _yuvarla(h["f_cool"]), "T_metal_max_K": _yuvarla(w["T_metal_max"]),
        "verim": _yuvarla(p["verim"]), "EI_NOx": _yuvarla(p["EI_NOx_lefebvre"]), "EI_CO": _yuvarla(p["EI_CO"]),
        "LBO_payi": _yuvarla(p["LBO_payi"]), "donus": don,
        "dP_donus_bolu_P3": _yuvarla(don["dP_Pa"] / P3_Pa),
        "kontrol_sayisi": d["ozet"]["kontrol_sayisi"], "basarisiz_kontroller": d["ozet"]["basarisiz"],
        "uyarilar": d["ozet"]["uyarilar"], "kontrol_ayrinti": _kontrol_ayrinti(d),
        "varsayimlar": [f"zarf örnek turboşaft isterinden sqrt(m/{TERS_AKIS_REF_DEBI}) = {olcek:.4g} ile ölçeklendi",
                        f"H_t = {Ht_bolu_H} H_liner, R_c = {Rc_bolu_Ht} H_t",
                        "tasarım dışı noktaların debisi tasarım debisi oranıyla ölçeklendi (P3, T3, FAR örnek isterden)"],
    }


# ---------------------------------------------------------------- genel hesap makinesi (özel aracı olmayan hesaplar)
_BIRIM = {  # SI çarpanı
    "": 1.0, "1": 1.0, "-": 1.0, "%": 0.01,
    "m": 1.0, "mm": 1e-3, "cm": 1e-2, "km": 1e3, "um": 1e-6, "µm": 1e-6, "in": 0.0254, "ft": 0.3048,
    "m2": 1.0, "mm2": 1e-6, "cm2": 1e-4, "m3": 1.0, "mm3": 1e-9, "cm3": 1e-6, "L": 1e-3, "l": 1e-3,
    "kg": 1.0, "g": 1e-3, "mg": 1e-6, "lb": 0.45359237, "t": 1e3,
    "s": 1.0, "ms": 1e-3, "min": 60.0, "h": 3600.0,
    "Pa": 1.0, "kPa": 1e3, "MPa": 1e6, "GPa": 1e9, "bar": 1e5, "mbar": 1e2, "atm": 101325.0, "psi": 6894.757,
    "N": 1.0, "kN": 1e3, "J": 1.0, "kJ": 1e3, "MJ": 1e6, "W": 1.0, "kW": 1e3, "MW": 1e6,
    "K": 1.0, "Hz": 1.0, "kHz": 1e3, "rad": 1.0, "deg": math.pi / 180, "rpm": 2 * math.pi / 60,
}


def _birim_carpani(birim: str) -> float:
    """'g/s', 'kg/m3', 'mm^2', 'kN*s', 'kg/(s*Pa^0.5)' gibi birimlerin SI çarpanı (°C gibi kaymalı birim yok)."""
    import re as _re
    b = (birim or "").strip().replace("·", "*").replace(" ", "")
    if b in _BIRIM:
        return _BIRIM[b]
    ifade = _re.sub(r"[A-Za-zµ%]+\d?", lambda m: f"({_BIRIM[m.group(0)]!r})" if m.group(0) in _BIRIM
                    else (_ for _ in ()).throw(ValueError(f"bilinmeyen birim: {m.group(0)}")), b).replace("^", "**")
    return float(_guvenli_hesap(ifade, {}))


def _guvenli_hesap(ifade: str, ortam: dict) -> float:
    import ast
    izin = {"sqrt": math.sqrt, "exp": math.exp, "log": math.log, "log10": math.log10, "sin": math.sin,
            "cos": math.cos, "tan": math.tan, "atan": math.atan, "asin": math.asin, "acos": math.acos,
            "pi": math.pi, "e": math.e, "abs": abs, "min": min, "max": max}
    agac = ast.parse(ifade, mode="eval")
    for d in ast.walk(agac):
        if isinstance(d, (ast.Attribute, ast.Subscript, ast.Lambda, ast.ListComp, ast.DictComp, ast.SetComp,
                          ast.GeneratorExp, ast.Starred)):
            raise ValueError("ifadede yalnız sayı, değişken, + - * / ** ( ) ve matematik fonksiyonları olabilir")
        if isinstance(d, ast.Name) and d.id not in ortam and d.id not in izin:
            raise ValueError(f"tanımsız değişken: {d.id}")
        if isinstance(d, ast.Call) and not (isinstance(d.func, ast.Name) and d.func.id in izin):
            raise ValueError("yalnız sqrt, exp, log, log10, sin, cos, tan, atan, asin, acos, abs, min, max çağrılabilir")
    return eval(compile(agac, "<ifade>", "eval"), {"__builtins__": {}}, {**izin, **ortam})  # noqa: S307


def hesap_makinesi(ifade: str, degiskenler: dict = None, sonuc_birimi: str = ""):
    """Özel aracı olmayan basit hesaplar için genel hesap makinesi. Değişkenler '6,6 g/s' ya da {"deger", "birim"}
    biçiminde verilir; hepsi SI'ya çevrilir, ifade SI'da hesaplanır, sonuç istenirse sonuc_birimi'ne çevrilir.
    Boyut denetimi yapmaz: ifadenin fiziksel doğruluğu çağıranın sorumluluğundadır. Dosya yazmaz."""
    import re as _re
    girdiler, ortam = {}, {}
    for ad, v in (degiskenler or {}).items():
        if isinstance(v, dict):
            deger, birim = float(v["deger"]), str(v.get("birim", ""))
        elif isinstance(v, str):
            m = _re.match(r"^\s*([-+]?[\d.,]+(?:[eE][-+]?\d+)?)\s*(.*)$", v)
            if not m:
                raise ValueError(f"{ad}: '{v}' sayı ve birim olarak okunamadı")
            deger, birim = float(m.group(1).replace(",", ".")), m.group(2)
        else:
            deger, birim = float(v), ""
        ortam[ad] = deger * _birim_carpani(birim)
        girdiler[ad] = {"verilen": f"{deger:g} {birim}".strip(), "SI": ortam[ad]}
    si = float(_guvenli_hesap(ifade, ortam))
    sonuc = si / _birim_carpani(sonuc_birimi) if sonuc_birimi else si
    return {"ifade": ifade, "girdiler": girdiler, "sonuc_SI": si, "sonuc": sonuc,
            "sonuc_birimi": sonuc_birimi or "SI",
            "iz": f"{ifade} | " + ", ".join(f"{k}={g['verilen']}" for k, g in girdiler.items()) + f" → {sonuc:.6g} "
                  + (sonuc_birimi or "(SI)"),
            "uyari": "Genel hesap makinesi: boyut denetimi yapmaz; formülü ve kabulünü yanıtta yaz. Özel araç varsa onu kullan."}


def _f(ad, aciklama, ozellik, zorunlu):
    return {"type": "function", "function": {"name": ad, "description": aciklama,
            "parameters": {"type": "object", "properties": ozellik, "required": zorunlu}}}


def _n(acik):
    return {"type": "number", "description": acik}


ARACLAR = {
    "hesap_makinesi": (hesap_makinesi, _f(
        "hesap_makinesi", "Genel hesap makinesi: özel bir araç yoksa ve girdiler istekte verilmişse kullan. Birimli "
        "değişkenleri ('6,6 g/s', '0,7 bar', '2,8 mm') SI'ya çevirir, ifadeyi hesaplar, sonucu istenen birime çevirir; "
        "formülü, girdileri ve sonucu iz olarak döndürür. Boyut denetimi yapmaz. Dosya yazmaz.",
        {"ifade": {"type": "string", "description": "Python sözdiziminde ifade, ör. 'm/(8*sqrt(dp*rho))'; "
                   "sqrt, exp, log, pi kullanılabilir"},
         "degiskenler": {"type": "object", "description": "ad → 'değer birim' metni ya da {deger, birim}; ör. "
                         "{\"m\": \"6,6 g/s\", \"dp\": \"0,7 bar\"}"},
         "sonuc_birimi": {"type": "string", "description": "sonucun yazılacağı birim (ör. 'mm', 'bar', 'kg/(s*Pa^0.5)'); "
                          "boşsa SI"}},
        ["ifade"])),
    "ters_akis_donus": (ters_akis_donus, _f(
        "ters_akis_donus", "Turboşaft ters akışlı odanın 180° dönüş kanalı: hacim, sıcak yüzey, S/V, dönüş yüzey payı, "
        "kayıp katsayısı K (yaklaşık) ve m_gaz/T4/P4 verilirse ΔP. Uzunluklar m.",
        {"r_mean_m": _n("liner ortalama yarıçapı, m"), "H_m": _n("liner yüksekliği, m"), "L_m": _n("liner boyu, m"),
         "H_t_m": _n("dönüş kanalı yüksekliği, m"), "R_c_m": _n("dönüş merkez hattı yarıçapı, m"),
         "m_gaz_kg_s": _n("gaz debisi, kg/s"), "T4_K": _n("K"), "P4_Pa": _n("Pa"),
         "H_t_cikis_m": _n("dönüş çıkış yüksekliği, m")}, ["r_mean_m", "H_m", "L_m", "H_t_m", "R_c_m"])),
    "ters_akis_tasarla": (ters_akis_tasarla, _f(
        "ters_akis_tasarla", "Turboşaft ters akışlı annular oda 1D tasarımı (liner + dönüş kanalı); örnek turboşaft "
        "isterinin tasarım noktası değiştirilir, zarf debiyle ölçeklenir (varsayım çıktıda yazılır).",
        {"m_hava_kg_s": _n("kg/s"), "P3_Pa": _n("Pa"), "T3_K": _n("K"), "T4_K": _n("K"),
         "dP34_P3": _n("toplam kayıp oranı, varsayılan 0.05"), "Rc_bolu_Ht": _n("varsayılan 1.5"),
         "Ht_bolu_H": _n("varsayılan 0.8"), "liner_malzemesi": {"type": "string"}},
        ["m_hava_kg_s", "P3_Pa", "T3_K", "T4_K"])),
    "aerojet_ister_analiz": (aerojet_ister_analiz, _f(
        "aerojet_ister_analiz", "Mevcut AeroJET-CC-R02 geometrisini (değiştirilmiş) isterlere göre 1D değerlendirir: "
        "ΔP_L/P3, φ_pz, PF, metal sıcaklığı, başarısız kontroller. degisiklikler ör. {\"m_air_kg_s\": 0.45, "
        "\"T4_K\": 1100}; izinli: m_air_kg_s, P3_Pa, T3_K, T4_K, dP_liner_over_P3_target, dP34_over_P3.",
        {"degisiklikler": {"type": "object"}}, [])),
    "aerojet_revizyon": (aerojet_revizyon, _f(
        "aerojet_revizyon", "Yeni isterlere göre delik çaplarını ayarlayıp yeni AeroJET revizyonu (.mitcad) yazar ve "
        "yeniden değerlendirir. Kasa, liner ve swirler değişmez. revizyon ör. 'R04'; var olan dosyanın üzerine yazmaz.",
        {"degisiklikler": {"type": "object"}, "revizyon": {"type": "string"}}, ["degisiklikler", "revizyon"])),
    "delik_siralari": (delik_siralari, _f(
        "delik_siralari", "Modeldeki delik sıraları: x, θ (ilk deliğin motor ekseni etrafındaki açısı), çap, adet, adım.",
        {"model": {"type": "string", "description": "ör. 'R02' ya da .mitcad yolu"}}, [])),
    "delik_kaydir": (delik_kaydir, _f(
        "delik_kaydir", "Liner delik sıralarını eksenel (x) ve/veya çevresel (θ) yönde kaydırıp yeni revizyon .mitcad "
        "yazar; çakışma ve cidar denetimi yapar, 1D analizle değerlendirir. hareketler ör. {\"OL3\": {\"dx\": 2, "
        "\"dtheta_adim\": 0.5}}; anahtarlar: x, dx (mm), theta, dtheta (derece), dtheta_adim (adım katı; 0.5 = "
        "delikler eskilerin arasına). Öğrenci onayından sonra çağır; var olan dosyanın üzerine yazmaz.",
        {"hareketler": {"type": "object"}, "revizyon": {"type": "string"}, "model": {"type": "string"}},
        ["hareketler", "revizyon"])),
    "delik_alanlari": (delik_alanlari, _f(
        "delik_alanlari", "Liner delik sıralarının geometrik alanı (N·π·d²/4), ister rol kuralına göre rol ataması, "
        "rol alan payları ve sektör başına alan. Bastırılmış desenleri bildirir ve varsayılan olarak toplamdan çıkarır. "
        "Dosya yazmaz.",
        {"model": {"type": "string", "description": "ör. 'R02' ya da .mitcad yolu"},
         "x_birincil_mm": _n("birincil bölge sonu, varsayılan 40.5"), "x_ikincil_mm": _n("ikincil bölge sonu, varsayılan 52"),
         "d_sogutma_mm": _n("soğutma deliği çap üst sınırı, varsayılan 2.0"),
         "bastirilmis_dahil": {"type": "boolean", "description": "bastırılmış desenleri toplama kat (varsayılan hayır)"},
         "n_sektor": _n("sektör sayısı, varsayılan 8")}, [])),
    "delik_esdeger": (delik_esdeger, _f(
        "delik_esdeger", "Delik sayısı değişince toplam alanı koruyan çap (yarıçap gerektirmez), çevresel adım, köprü "
        "(ligament) kontrolü ve sektör periyodikliği; N sektörün katı değilse en yakın periyodik seçenekleri de hesaplar. "
        "sira=OL3 gibi verilirse mevcut N, d ve liner yarıçapı modelden alınır. Dosya yazmaz.",
        {"N_eski": _n("mevcut delik sayısı (360°); sira verilirse modelden"), "d_eski_mm": _n("mevcut çap, mm; sira verilirse modelden"),
         "N_yeni": _n("yeni delik sayısı"),
         "R_mm": _n("deliklerin bulunduğu liner yarıçapı, mm; yalnız adım/köprü için, sira verilirse modelden"),
         "n_sektor": _n("varsayılan 8"),
         "kopru_min_bolu_d": _n("köprü ≥ k·d, varsayılan 1.0"), "kopru_min_mm": _n("köprü alt sınırı, varsayılan 3 mm"),
         "sira": {"type": "string", "description": "delik sırası adı (ör. OL3); eksik girdiler modelden alınır"},
         "model": {"type": "string", "description": "revizyon (R02) ya da .mitcad yolu; varsayılan R02"}},
        ["N_yeni"])),
    "yakit_hava_orani": (yakit_hava_orani, _f(
        "yakit_hava_orani", "Debilerden anlık/genel FAR ve φ; lbo_far verilirse FAR/LBO oranı, birincil_pay verilirse "
        "birincil bölge φ'si (tam karışım kabulü). Dosya yazmaz.",
        {"m_yakit_kg_s": _n("yakıt debisi, kg/s"), "m_hava_kg_s": _n("hava debisi, kg/s"), "hc_orani": _n("Jet-A 1.92"),
         "lbo_far": _n("sönme FAR'ı (isteğe bağlı)"), "birincil_pay": _n("birincil bölge hava payı 0-1 (isteğe bağlı)")},
        ["m_yakit_kg_s", "m_hava_kg_s"])),
    "stokiyometrik_far": (stokiyometrik_far, _f(
        "stokiyometrik_far", "CH_y yakıtın stokiyometrik yakıt/hava kütle oranı.",
        {"hc_orani": _n("H/C mol oranı (Jet-A 1.92)")}, [])),
    "alev_sicakligi": (alev_sicakligi, _f(
        "alev_sicakligi", "Jet-A için yakıt/hava oranı ve giriş sıcaklığından adyabatik ürün sıcaklığı (K). "
        "P3_Pa verilirse ayrışmalı denge sıcaklığı da döner.",
        {"FAR": _n("yakıt/hava kütle oranı"), "T3_K": _n("hava giriş sıcaklığı, K"),
         "verim": _n("yanma verimi (0-1), varsayılan 1"), "P3_Pa": _n("basınç, Pa (isteğe bağlı)")},
        ["FAR", "T3_K"])),
    "far_hesapla": (far_hesapla, _f(
        "far_hesapla", "Jet-A için istenen çıkış sıcaklığını (T4) veren toplam yakıt/hava oranı.",
        {"T4_K": _n("çıkış sıcaklığı, K"), "T3_K": _n("giriş sıcaklığı, K"), "verim": _n("yanma verimi, varsayılan 1")},
        ["T4_K", "T3_K"])),
    "referans_alani": (referans_alani, _f(
        "referans_alani", "Aerodinamik referans alanı: dP34/P3 = (R/2)(m sqrt(T3)/(A P3))^2 PLF.",
        {"m_hava_kg_s": _n("hava debisi"), "T3_K": _n("K"), "P3_Pa": _n("Pa"),
         "dP34_P3": _n("toplam basınç kaybı oranı"), "PLF": _n("basınç kaybı faktörü")},
        ["m_hava_kg_s", "T3_K", "P3_Pa", "dP34_P3", "PLF"])),
    "theta_parametresi": (theta_parametresi, _f(
        "theta_parametresi", "Lefebvre theta yükleme parametresi (SI birimler).",
        {"P3_Pa": _n("Pa"), "A_ref_m2": _n("m2"), "D_ref_m": _n("referans (kasa) halka yüksekliği, m — çap değil"),
         "T3_K": _n("K"), "m_hava_kg_s": _n("kg/s"),
         "phi_pz": _n("birincil bölge eşdeğerlik oranı (b korelasyonu 0.6-1.4 aralığında geçerli)")},
        ["P3_Pa", "A_ref_m2", "D_ref_m", "T3_K", "m_hava_kg_s", "phi_pz"])),
    "hava_dagilimi": (hava_dagilimi, _f(
        "hava_dagilimi", "Jet-A için bölgesel hava dağılımı (toplam hava kesirleri).",
        {"FAR": _n("toplam yakıt/hava oranı"), "phi_birincil": _n("birincil bölge phi"),
         "phi_ikincil": _n("ikincil bölge sonu kümülatif phi"), "f_sogutma": _n("soğutma hava kesri"),
         "kubbe_orani": _n("birincil havanın kubbe/swirler payı, varsayılan 0.5")},
        ["FAR", "phi_birincil", "phi_ikincil", "f_sogutma"])),
    "swirler_boyutu": (swirler_boyutu, _f(
        "swirler_boyutu", "Eksenel kanatlı swirler: etkin alan, dış/göbek çapı ve swirl sayısı.",
        {"m_swirler_kg_s": _n("swirler başına debi"), "P3_Pa": _n("Pa"), "T3_K": _n("K"),
         "dP_Pa": _n("swirler basınç düşümü, Pa"), "kanat_acisi_deg": _n("derece, varsayılan 45"),
         "gobek_orani": _n("göbek/dış çap oranı, varsayılan 0.5")},
        ["m_swirler_kg_s", "P3_Pa", "T3_K", "dP_Pa"])),
    "delik_cd": (delik_cd, _f(
        "delik_cd", "Liner deliği boşaltma katsayısı (Kaddah): K = 1 + dP_L/q_anulus, alfa = m_delik/m_anulus.",
        {"dPL_bolu_q_anulus": _n("liner basınç düşümü / anülüs dinamik basıncı"),
         "alfa": _n("delik debisi / anülüs debisi"), "dalmis": {"type": "boolean", "description": "dalmış (plunged) delik"}},
        ["dPL_bolu_q_anulus", "alfa"])),
    "burkulma_basinci": (burkulma_basinci, _f(
        "burkulma_basinci", "Dış basınç altında silindirik liner kritik burkulma basıncı (Windenburg-Trilling).",
        {"E_Pa": _n("elastisite modülü"), "nu": _n("Poisson oranı"), "t_m": _n("cidar kalınlığı"),
         "D_m": _n("çap"), "L_m": _n("destekler arası boy")},
        ["E_Pa", "nu", "t_m", "D_m", "L_m"])),
    "pattern_factor": (pattern_factor, _f(
        "pattern_factor", "Çıkış sıcaklık dağılımı faktörü PF = 1 - exp(-1/(A (L/D) (dP_L/q_ref))).",
        {"L_bolu_D": _n("liner boy/yükseklik"), "dPL_bolu_qref": _n("liner basınç düşümü / referans dinamik basınç"),
         "A": _n("korelasyon sabiti; varsayılan 0.07 (doğrulanmalı: Lefebvre annular için 0.05 verir)")},
        ["L_bolu_D", "dPL_bolu_qref"])),
    "yanma_odasi_tasarla": (yanma_odasi_tasarla, _f(
        "yanma_odasi_tasarla", "Annular yanma odasının uçtan uca 1D aero-termal + mekanik ön tasarımı "
        "(örnek turbofan zarfı, tasarım noktası değiştirilerek).",
        {"m_hava_kg_s": _n("kg/s"), "P3_Pa": _n("Pa"), "T3_K": _n("K"), "T4_K": _n("K"),
         "dP34_P3": _n("varsayılan 0.055"),
         "liner_malzemesi": {"type": "string", "description": "Haynes230, HastelloyX, ... (varsayılan Haynes230)"},
         "sogutma": {"type": "string", "enum": ["effusion", "film", "none"], "description": "soğutma türü"}},
        ["m_hava_kg_s", "P3_Pa", "T3_K", "T4_K"])),
}

SEMALAR = [v[1] for v in ARACLAR.values()]


def calistir(ad: str, argumanlar: dict) -> dict:
    if ad not in ARACLAR:
        return {"hata": f"bilinmeyen araç: {ad}"}
    try:
        return ARACLAR[ad][0](**argumanlar)
    except Exception as e:  # model hatalı argüman verebilir
        return {"hata": f"{type(e).__name__}: {e}"}
