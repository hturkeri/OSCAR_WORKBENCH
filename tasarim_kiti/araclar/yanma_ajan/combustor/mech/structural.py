"""Mekanik/yapısal ön kontroller: liner (burkulma, çember gerilmesi, ısıl gerilme, sürünme, LCF),
kasa (çeper kalınlığı, patlama payı, iç kasa burkulması), titreşim (kabuk modları vs akustik modlar), kütle.

Yöntemler ve sınırlamalar docs/yontemler.md'de. Bunlar el hesabı düzeyinde ön boyutlandırma
kontrolleridir; kesin onay için FEA (ör. OSCAR/termal-yapısal) gerekir.
"""
from __future__ import annotations

import math

from .. import thermo
from ..common import Checks
from .materials import Material


def pcr_external(E, nu, t, D, L):
    """Dış basınç altında silindir kritik burkulma basıncı (Windenburg-Trilling kısa silindir,
    uzun silindir sınırıyla)."""
    tD = t / D
    LD = L / D
    den = (1 - nu**2) ** 0.75 * (LD - 0.45 * math.sqrt(tD))
    p_long = 2 * E / (1 - nu**2) * tD**3
    p_short = 2.42 * E * tD**2.5 / den if den > 0 else p_long  # formül geçersiz -> muhafazakâr uzun silindir
    return max(p_short, p_long), p_short, p_long


def shell_frequency(E, nu, rho, R, h, L, m, n):
    """Basit mesnetli silindirik kabuk (Donnell-Mushtari, Soedel) doğal frekansı, Hz."""
    lam = m * math.pi * R / L
    a = (1 - nu**2) * lam**4 / (lam**2 + n**2) ** 2
    b = h**2 / (12 * R**2) * (lam**2 + n**2) ** 2
    w2 = E / (rho * R**2 * (1 - nu**2)) * (a + b)
    return math.sqrt(w2) / (2 * math.pi)


def liner_checks(req, op, geo, holes, wall, checks: Checks) -> dict:
    opts = req["design_options"]
    tg = req["targets"]
    mat = Material(req["materials"]["liner"])
    t = opts["liner_thickness_m"]
    dPL = geo["dPL_P3"] * op["P3"]
    # rijitleyici aralığı: film yarık halkaları; efüzyonda halka yok -> liner boyu (ya da kullanıcı değeri)
    seg = opts.get("liner_stiffener_pitch_m") or (
        geo["L_liner"] if opts.get("cooling_type") == "effusion" else holes["slot_pitch"])
    res = {"malzeme": mat.name, "t": t, "segment_L": seg}
    for s, r_key in (("dis", "r_liner_outer"), ("ic", "r_liner_inner")):
        r = geo[r_key]
        D = 2 * r
        Tm = wall[s]["T_w1_max"]
        Tmean = Tm - 0.5 * wall[s]["dT_duvar_max"]
        E = mat.E(Tmean)
        # çember gerilmesi (dış liner bası, iç liner çeki)
        s_hoop = dPL * r / t
        o = {"r": r, "T_metal_max": Tm, "T_ortalama": Tmean, "sigma_cember": s_hoop}
        if s == "dis":
            pcr, ps, pl = pcr_external(E, mat.nu, t, D, seg)
            o.update({"p_kritik": pcr, "burkulma_SF": pcr / dPL})
            checks.add(f"Dış liner burkulma emniyeti", pcr / dPL, tg["buckling_safety_factor_min"],
                       pcr / dPL >= tg["buckling_safety_factor_min"], "-", category="mekanik")
        # sürünme
        cr = mat.rupture_life_h(s_hoop, Tm)
        o["surunme"] = cr
        checks.add(f"{'Dış' if s == 'dis' else 'İç'} liner sürünme ömrü", cr["t_r_h"], tg["creep_life_h"],
                   cr["t_r_h"] >= tg["creep_life_h"], "h",
                   note="LMP tablosu dışında ekstrapolasyon" if cr["ekstrapolasyon"] else "", category="mekanik")
        # ısıl gerilme (kalınlık boyunca doğrusal gradyan, kenarları tutulu plaka)
        dT = wall[s]["dT_duvar_max"]
        s_th = E * mat.alpha(Tmean) * dT / (2 * (1 - mat.nu))
        o["sigma_isil"] = s_th
        o["sigma_y_sicak"] = mat.sy(Tm)
        checks.add(f"{'Dış' if s == 'dis' else 'İç'} liner ısıl gerilme / akma", s_th, mat.sy(Tm),
                   s_th <= mat.sy(Tm), "Pa", category="mekanik", severity="uyari")
        # LCF: soğuktan sıcağa çevrim; birim şekil değiştirme aralığı
        Kt = opts.get("lcf_stress_concentration", 1.0)
        d_eps = Kt * mat.alpha(Tmean) * dT / (1 - mat.nu)
        N = mat.lcf_cycles(d_eps, Tm)
        o.update({"lcf_d_eps": d_eps, "lcf_N": N})
        checks.add(f"{'Dış' if s == 'dis' else 'İç'} liner LCF ömrü", N, tg["lcf_cycles"], N >= tg["lcf_cycles"],
                   "çevrim", category="mekanik")
        checks.add(f"{'Dış' if s == 'dis' else 'İç'} liner metal sıcaklığı", Tm, tg["liner_metal_T_max_K"],
                   Tm <= tg["liner_metal_T_max_K"], "K", category="termal")
        if Tm > mat.d.get("T_max_use", 1e9):
            checks.add("Malzeme kullanım sıcaklığı", Tm, mat.d["T_max_use"], False, "K", category="mekanik")
        res[s] = o
    return res


def casing_checks(req, op, geo, checks: Checks) -> dict:
    opts = req["design_options"]
    mat = Material(req["materials"]["casing"])
    P3, T3 = op["P3"], op["T3"]
    T = T3 + 30.0
    P_proof = P3 * req["targets"].get("casing_proof_factor", 1.5)
    s_allow = min(mat.sy(T) / 1.5, mat.su(T) / 2.4)
    r_o = geo["r_casing_outer"]
    t_req = P_proof * r_o / s_allow
    t = opts.get("casing_material_thickness_m") or max(t_req, 0.002)
    burst = mat.su(T) * t / r_o
    res = {"malzeme": mat.name, "T": T, "dis_kasa": {"r": r_o, "t_gerekli": t_req, "t": t,
                                                       "patlama_basinci": burst, "patlama_orani": burst / P3}}
    checks.add("Dış kasa patlama oranı (P_patlama/P3)", burst / P3, 2.0 * 1.5, burst / P3 >= 3.0, "-",
               category="mekanik")
    # iç kasa: dış basınç P3 - P_bore
    p_bore = P3 * req["envelope"].get("inner_bore_pressure_ratio", 0.3)
    dp = P3 - p_bore
    r_i = geo["r_casing_inner"]
    t_i = opts.get("inner_casing_thickness_m") or max(t, 0.003)
    seg = req["envelope"].get("inner_casing_unsupported_length_m", geo["L_liner"])
    pcr, _, _ = pcr_external(mat.E(T), mat.nu, t_i, 2 * r_i, seg)
    res["ic_kasa"] = {"r": r_i, "t": t_i, "dP": dp, "p_kritik": pcr, "SF": pcr / dp}
    checks.add("İç kasa burkulma emniyeti", pcr / dp, req["targets"]["buckling_safety_factor_min"],
               pcr / dp >= req["targets"]["buckling_safety_factor_min"], "-", category="mekanik")
    return res


def vibration_checks(req, op, geo, wall, checks: Checks) -> dict:
    """Liner kabuk modları ile yanma odası akustik modlarının frekans ayrımı (+ motor devir katları)."""
    opts = req["design_options"]
    mat = Material(req["materials"]["liner"])
    t = opts["liner_thickness_m"]
    L = geo["L_liner"]
    Tm = 0.5 * (wall["dis"]["T_w1_max"] + wall["ic"]["T_w1_max"])
    shell = []
    for s, r in (("dis", geo["r_liner_outer"]), ("ic", geo["r_liner_inner"])):
        for m_ in (1, 2, 3):
            for n in range(2, 41):
                f = shell_frequency(mat.E(Tm), mat.nu, mat.rho, r, t, L, m_, n)
                shell.append({"duvar": s, "m": m_, "n": n, "f": f})
    shell.sort(key=lambda d: d["f"])
    low = shell[:8]
    # akustik
    Tavg = 0.5 * (op["T4"] + max(wall["T_gaz"]))
    c = thermo.speed_of_sound(Tavg, 1.3)
    ac = [{"tip": f"boyuna k={k}", "f": k * c / (2 * L)} for k in (1, 2, 3)]
    ac += [{"tip": f"çevresel n={n}", "f": n * c / (2 * math.pi * geo["r_mean"])} for n in range(1, 7)]
    marg = req["targets"]["frequency_margin_min"]
    clashes = []
    for sm in low:
        for a in ac:
            if abs(sm["f"] / a["f"] - 1) < marg:
                clashes.append({"kabuk": sm, "akustik": a, "ayrim": sm["f"] / a["f"] - 1})
    rpm = req["envelope"].get("shaft_speed_rpm")
    eo = []
    if rpm:
        for k in range(1, 5):
            f_eo = k * rpm / 60
            for sm in low:
                if abs(sm["f"] / f_eo - 1) < marg:
                    eo.append({"EO": k, "f_EO": f_eo, "kabuk": sm})
    checks.add("Kabuk-akustik frekans çakışması sayısı", len(clashes), 0, len(clashes) == 0, "adet",
               category="dinamik", severity="uyari")
    if rpm:
        checks.add("Kabuk-motor devir katı çakışması", len(eo), 0, len(eo) == 0, "adet", category="dinamik",
                   severity="uyari")
    return {"ses_hizi": c, "kabuk_modlari": low, "akustik_modlar": ac, "cakisma": clashes, "EO_cakisma": eo}


def mass_estimate(req, geo, cas) -> dict:
    opts = req["design_options"]
    ml = Material(req["materials"]["liner"])
    mc = Material(req["materials"]["casing"])
    L = geo["L_liner"]
    t = opts["liner_thickness_m"]
    liners = 2 * math.pi * (geo["r_liner_outer"] + geo["r_liner_inner"]) * L * t * ml.rho * 1.15  # +%15 halka/flanş
    dome = math.pi * (geo["r_liner_outer"] ** 2 - geo["r_liner_inner"] ** 2) * 2 * t * ml.rho
    Lc = L * 1.4
    casings = 2 * math.pi * (geo["r_casing_outer"] * cas["dis_kasa"]["t"] + geo["r_casing_inner"] * cas["ic_kasa"]["t"]) * Lc * mc.rho
    return {"liner_kg": liners, "kubbe_kg": dome, "kasa_kg": casings, "toplam_kg": liners + dome + casings}
