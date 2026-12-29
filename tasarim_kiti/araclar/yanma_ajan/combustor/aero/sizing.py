"""Ön boyutlandırma: çalışma noktası, hava dağılımı, referans alanı, liner ve bölge uzunlukları.

Yöntem: Lefebvre & Ballal (2010), Bölüm 4-5-7 (ayrıntı: docs/yontemler.md).
"""
from __future__ import annotations

import math

from .. import thermo
from ..common import bisect, corr

R_AIR = 287.05


def operating_point(fuel: thermo.Fuel, p: dict) -> dict:
    """FAR / T4 tamamlar, yakıt debisini hesaplar."""
    m = p["m_air_kg_s"]
    T3 = p["T3_K"]
    eta = p.get("combustion_efficiency", 0.999)
    if p.get("FAR") is not None:
        far = p["FAR"]
        T4 = thermo.flame_temperature(fuel, far, T3, eta)
    else:
        T4 = p["T4_K"]
        far = thermo.far_for_temperature(fuel, T4, T3, eta)
    return {"name": p.get("name", "nokta"), "m_air": m, "P3": p["P3_Pa"], "T3": T3, "T4": T4, "FAR": far,
            "m_fuel": far * m, "phi_overall": far / fuel.far_stoich, "eta_assumed": eta}


def air_split(fuel: thermo.Fuel, op: dict, opts: dict, f_cool: float) -> dict:
    """Bölgesel hava dağılımı (toplam hava kesirleri).

    f_pz: birincil bölge (kubbe/swirler + birincil delikler), phi_pz hedefi ile
    f_sz: ikincil bölge delikleri, kümülatif phi_sz hedefi ile
    f_dz: seyreltme delikleri (kalan)
    f_cool: duvar soğutması (film yarıkları), bölge hesabına katılmaz (duvara yakın kalır varsayımı)
    """
    far = op["FAR"]
    fst = fuel.far_stoich
    f_pz = far / (opts["phi_primary"] * fst)
    f_cum_sz = far / (opts["phi_secondary"] * fst)
    f_sz = max(f_cum_sz - f_pz, 0.0)
    f_dz = 1.0 - f_cool - f_pz - f_sz
    warnings = []
    if f_dz < 0.05:
        warnings.append(f"Seyreltme havası çok az (f_dz={f_dz:.3f}). phi_primary/phi_secondary artırın ya da soğutmayı azaltın.")
    dome = opts["dome_air_fraction_of_primary"]
    return {
        "f_pz": f_pz, "f_dome_swirler": f_pz * dome, "f_primary_jets": f_pz * (1 - dome),
        "f_sz": f_sz, "f_dz": f_dz, "f_cool": f_cool,
        "phi_pz": opts["phi_primary"], "phi_sz_cum": opts["phi_secondary"],
        "uyarilar": warnings,
    }


def theta_b(phi: float) -> float:
    """Lefebvre: b = 245(1.39 + ln phi) (phi<1), b = 170(2 - ln phi) (phi>=1)."""
    return 245.0 * (1.39 + math.log(phi)) if phi < 1.0 else 170.0 * (2.0 - math.log(phi))


def theta_param(P3: float, A_ref: float, D_ref: float, T3: float, m_air: float, phi_pz: float) -> float:
    """Lefebvre theta yükleme parametresi (SI: Pa, m2, m, K, kg/s)."""
    return P3**1.75 * A_ref * D_ref**0.75 * math.exp(T3 / theta_b(phi_pz)) / m_air


def reference_area_aero(m: float, T3: float, P3: float, dP34_P3: float, PLF: float) -> float:
    """dP3-4/P3 = (R/2)(m sqrt(T3)/(A P3))^2 * PLF  ->  A_ref."""
    return math.sqrt(R_AIR / 2.0 * (m * math.sqrt(T3) / P3) ** 2 * PLF / dP34_P3)


def mean_radius(env: dict) -> float:
    if env.get("mean_radius_m"):
        return env["mean_radius_m"]
    rs = []
    for k in ("compressor_exit", "turbine_inlet"):
        if env.get(k):
            rs.append(0.5 * (env[k]["r_hub_m"] + env[k]["r_tip_m"]))
    return sum(rs) / len(rs)


def size_annular(req: dict, op: dict, split: dict, fuel: thermo.Fuel | None = None) -> dict:
    """Annular kasa / liner ana boyutları."""
    dp = req["design_point"]
    opts = req["design_options"]
    env = req.get("envelope", {})
    ctype = req["combustor_type"]
    PLF = dp.get("pressure_loss_factor") or corr("pressure_loss_factor_typical")["deger"][ctype]
    dP34 = dp["dP34_over_P3"]
    dPL = dP34 - dp["dP_diffuser_over_P3"]
    m, T3, P3 = op["m_air"], op["T3"], op["P3"]
    rm = mean_radius(env)

    A_aero = reference_area_aero(m, T3, P3, dP34, PLF)
    # Referans hız üst sınırı (kalış süresi / stabilite için tasarım tercihi)
    U_max = opts.get("U_ref_max_m_s")
    A_vel = m / (P3 / (R_AIR * T3) * U_max) if U_max else 0.0
    # Kimyasal (theta) ölçüt: tüm çalışma noktalarında theta >= theta_min (en kritik nokta yönetir)
    th_min = req["targets"].get("theta_min") or corr("theta_efficiency")["theta_min_99pct"]
    pts = [(op, split["phi_pz"])]
    if fuel is not None:
        for p in req.get("off_design_points", []):
            if p.get("sizing", True):
                o = operating_point(fuel, p)
                pts.append((o, max(0.4, min(1.6, o["FAR"] / (split["f_pz"] * fuel.far_stoich)))))
    A_chem, chem_pt = 1e-5, op["name"]
    for o, phi in pts:
        def th(A, o=o, phi=phi):
            return theta_param(o["P3"], A, A / (2 * math.pi * rm), o["T3"], o["m_air"], phi) - th_min
        Ac = bisect(th, 1e-5, 50.0, tol=1e-9) if th(1e-5) < 0 else 1e-5
        if Ac > A_chem:
            A_chem, chem_pt = Ac, o["name"]
    cands = {"aerodinamik (basınç kaybı, PLF)": A_aero, f"kimyasal (theta, nokta: {chem_pt})": A_chem,
             f"referans hız sınırı (U_ref <= {U_max} m/s)": A_vel}
    governing = max(cands, key=cands.get)
    A_ref = cands[governing]
    phi_pz = split["phi_pz"]
    D_ref = A_ref / (2 * math.pi * rm)
    r_co = rm + D_ref / 2
    r_ci = rm - D_ref / 2
    k = opts["k_liner_area_ratio"]
    H = k * D_ref
    r_lo = rm + H / 2
    r_li = rm - H / 2
    A_L = math.pi * (r_lo**2 - r_li**2)
    q_ref = m**2 * R_AIR * T3 / (2 * P3 * A_ref**2)
    U_ref = m / (P3 / (R_AIR * T3) * A_ref)
    dPL_qref = dPL * P3 / q_ref
    PLF_actual = dP34 * P3 / q_ref
    theta = theta_param(P3, A_ref, D_ref, T3, m, phi_pz)

    # Bölge uzunlukları
    z = corr("zone_lengths")
    L_pz = z["primary_over_DL"] * H
    L_sz = z["secondary_over_DL"] * H
    pf_t = req["targets"]["pattern_factor_max"]
    A_pf = corr("pattern_factor")["A"][ctype]
    LD_pf = -1.0 / (A_pf * math.log(1 - pf_t) * dPL_qref)
    L_L = max(LD_pf * H, L_pz + L_sz + opts.get("dilution_min_over_DL", z["dilution_min_over_DL"]) * H)
    L_dz = L_L - L_pz - L_sz
    PF = pattern_factor(L_L / H, dPL_qref, A_pf)
    return {
        "r_mean": rm, "A_ref": A_ref, "A_ref_aero": A_aero, "A_ref_chem": A_chem, "A_ref_hiz": A_vel,
        "A_ref_yoneten": governing,
        "D_ref": D_ref, "r_casing_outer": r_co, "r_casing_inner": r_ci,
        "k": k, "H_liner": H, "r_liner_outer": r_lo, "r_liner_inner": r_li, "A_liner": A_L,
        "q_ref": q_ref, "U_ref": U_ref, "PLF": PLF_actual, "PLF_girdi": PLF, "dP34_P3": dP34, "dPL_P3": dPL, "dPL_qref": dPL_qref,
        "theta": theta, "theta_min": th_min,
        "L_pz": L_pz, "L_sz": L_sz, "L_dz": L_dz, "L_liner": L_L, "pattern_factor": PF,
        "V_liner": A_L * L_L, "V_pz": A_L * L_pz,
    }


def pattern_factor(L_over_D: float, dPL_qref: float, A: float) -> float:
    return 1.0 - math.exp(-1.0 / (A * L_over_D * dPL_qref))
