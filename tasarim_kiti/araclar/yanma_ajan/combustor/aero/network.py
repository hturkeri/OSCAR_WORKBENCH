"""Mevcut (verilen) geometrinin akış analizi: delik/swirler etkin alanlarından hava dağılımı,
liner basınç düşümü, jet parametreleri. MitCad modelinden okunan geometriyle çalışır.

Varsayımlar (ilk seviye ağ modeli):
- Tüm delikler ve swirler aynı toplam-statik basınç düşümünü (ΔP_L) görür (anülüs boyunca statik basınç
  değişimi ihmal; Kaddah Cd'si anülüs dinamik basıncını hesaba katar).
- Swirler etkin alanı = Cd_sw * n * pi (r_tip^2 - r_hub^2) * cos(kanat açısı) (kanat blokajı ihmal).
- Sıra rolleri (birincil / ikincil / seyreltme / soğutma) x konumu ve çapa göre atanır; isterde
  geometry_source.row_roles ile elle verilebilir.
"""
from __future__ import annotations

import math

from .. import thermo
from ..common import corr
from ..geometry import mitcad_io
from .holes import kaddah_cd

R_AIR = 287.05


def build_geometry(md: dict, gs: dict) -> dict:
    """MitCad modelinden 1D geometri sözlüğü (SI)."""
    pub = md["published"]
    prof = mitcad_io.liner_profile(md)
    mm = 1e-3
    L = pub["FT_l"] * mm
    i_ref = min(range(len(prof["x"])), key=lambda i: abs(prof["x"][i] - 0.25 * pub["FT_l"]))
    r_lo = prof["OL_soguk"][i_ref] * mm
    r_li = prof["IL_soguk"][i_ref] * mm
    t_w = (prof["OL_soguk"][i_ref] - prof["OL_sicak"][i_ref]) * mm
    r_co = max(v for v in prof["kasa_dis"] if v) * mm
    r_ci = (pub.get("ST_r") or min(v for v in prof["kasa_ic"] if v)) * mm
    sector = md.get("sector_deg") or gs.get("sector_deg")
    n_inj = int(round(360.0 / sector)) if sector else gs.get("n_injectors")
    H = r_lo - r_li
    A_ref = math.pi * (r_co**2 - r_ci**2)
    A_L = math.pi * (r_lo**2 - r_li**2)
    return {"prof": prof, "L_liner": L, "r_liner_outer": r_lo, "r_liner_inner": r_li, "liner_t": t_w,
            "r_casing_outer": r_co, "r_casing_inner": r_ci, "r_mean": 0.5 * (r_lo + r_li), "H_liner": H,
            "A_ref": A_ref, "D_ref": r_co - r_ci, "A_liner": A_L, "k": A_L / A_ref, "n_inj": n_inj,
            "sector_deg": sector, "V_liner": A_L * L}


def _r_at(prof, key, x_mm):
    xs = prof["x"]
    for i in range(len(xs) - 1):
        if xs[i] <= x_mm <= xs[i + 1]:
            a, b = prof[key][i], prof[key][i + 1]
            return a + (b - a) * (x_mm - xs[i]) / (xs[i + 1] - xs[i])
    return prof[key][-1]


def assign_roles(rows: list, gs: dict, L_mm: float) -> None:
    roles = gs.get("row_roles", {})
    x_pz = gs.get("x_pz_end_mm", 0.45 * L_mm)
    x_sz = gs.get("x_sz_end_mm", 0.58 * L_mm)
    d_cool = gs.get("cooling_hole_d_max_mm", 2.0)
    for r in rows:
        if r["ad"] in roles:
            r["rol"] = roles[r["ad"]]
        elif r["d_mm"] <= d_cool:
            r["rol"] = "sogutma"
        elif r["x_mm"] <= x_pz:
            r["rol"] = "birincil"
        elif r["x_mm"] <= x_sz:
            r["rol"] = "ikincil"
        else:
            r["rol"] = "seyreltme"


def analyze(req: dict, fuel: thermo.Fuel, op: dict, md: dict) -> dict:
    gs = req.get("geometry_source", {})
    dp = req["design_point"]
    g = build_geometry(md, gs)
    rows = mitcad_io.hole_rows(md)
    assign_roles(rows, gs, md["published"]["FT_l"])
    pub = md["published"]
    m, P3, T3 = op["m_air"], op["P3"], op["T3"]
    rho3 = P3 / (R_AIR * T3)
    mm = 1e-3
    use_model_N = gs.get("use_model_N", False)
    for r in rows:
        r["N_hesap"] = r["N_modelde"] if use_model_N else r["N"]
        r["A_geo"] = r["N_hesap"] * math.pi * (r["d_mm"] * mm) ** 2 / 4
        r["x"] = r["x_mm"] * mm
    # swirler
    th = math.radians(pub.get("SW_Vane_angle", 45.0))
    Cd_sw = gs.get("Cd_swirler", corr("swirler")["Cd_swirler"])
    A_sw_geo = g["n_inj"] * math.pi * ((pub["SW_r_tip"] * mm) ** 2 - (pub["SW_r_hub"] * mm) ** 2) * math.cos(th)
    A_sw_eff = Cd_sw * A_sw_geo
    # annulus areas at each row
    prof = g["prof"]
    for r in rows:
        if r["duvar"] == "dis":
            ro = _r_at(prof, "kasa_dis", r["x_mm"]) * mm
            ri = _r_at(prof, "OL_soguk", r["x_mm"]) * mm
        else:
            ro = _r_at(prof, "IL_soguk", r["x_mm"]) * mm
            ri = _r_at(prof, "kasa_ic", r["x_mm"]) * mm
        r["A_anulus"] = math.pi * (ro**2 - ri**2)
        r["r_duvar"] = ri if r["duvar"] == "dis" else ro
        r["H_yerel"] = (_r_at(prof, "OL_sicak", r["x_mm"]) - _r_at(prof, "IL_sicak", r["x_mm"])) * mm
    # Cd iterasyonu (Kaddah)
    for r in rows:
        r["Cd"] = 0.6
    for _ in range(40):
        CdA = sum(r["Cd"] * r["A_geo"] for r in rows) + A_sw_eff
        dPL = (m / CdA) ** 2 / (2 * rho3)
        for r in rows:
            r["m"] = m * r["Cd"] * r["A_geo"] / CdA
        for r in rows:
            m_an = sum(q["m"] for q in rows if q["duvar"] == r["duvar"] and q["x"] >= r["x"] - 1e-12)
            q_an = m_an**2 / (2 * rho3 * r["A_anulus"] ** 2)
            r["m_anulus"], r["q_anulus"] = m_an, q_an
            r["K"] = 1 + dPL / q_an
            r["alpha"] = r["m"] / m_an
            r["Cd"] = kaddah_cd(r["K"], r["alpha"], gs.get("hole_type") == "plunged")
    m_sw = m * A_sw_eff / CdA
    # fraksiyonlar
    f = {"swirler": m_sw / m}
    for role in ("birincil", "ikincil", "seyreltme", "sogutma"):
        f[role] = sum(r["m"] for r in rows if r["rol"] == role) / m
    f_pz = f["swirler"] + f["birincil"]
    fst = fuel.far_stoich
    split = {"f_pz": f_pz, "f_dome_swirler": f["swirler"], "f_primary_jets": f["birincil"], "f_sz": f["ikincil"],
             "f_dz": f["seyreltme"], "f_cool": f["sogutma"], "phi_pz": op["FAR"] / (f_pz * fst),
             "phi_sz_cum": op["FAR"] / ((f_pz + f["ikincil"]) * fst), "uyarilar": []}
    # jetler: çapraz akış ve nüfuz
    P_L = P3 - dPL
    U_jet = math.sqrt(2 * dPL / rho3)
    cum = m_sw + op["m_fuel"]
    for x in sorted({r["x"] for r in rows}):
        at = [r for r in rows if abs(r["x"] - x) < 1e-12]
        far_c = op["m_fuel"] / max(cum - op["m_fuel"], 1e-9)
        Tg = thermo.T_flame(fuel, min(far_c, 1.6 * fst), T3, P3)
        rho_g = P_L / (R_AIR * Tg)
        A_loc = math.pi * (_r_at(prof, "OL_sicak", x / mm) ** 2 - _r_at(prof, "IL_sicak", x / mm) ** 2) * mm**2
        U_g = cum / (rho_g * A_loc)
        J = rho3 * U_jet**2 / (rho_g * U_g**2)
        for r in at:
            dj = r["d_mm"] * mm * math.sqrt(r["Cd"])
            Y = corr("jet_penetration")["katsayi"] * dj * math.sqrt(J)
            S = 2 * math.pi * r["r_duvar"] / r["N_hesap"]
            r.update({"T_capraz": Tg, "U_capraz": U_g, "J": J, "U_jet": U_jet, "Y_max": Y,
                      "Y_max_over_halfH": Y / (r["H_yerel"] / 2), "C_holdeman": S / r["H_yerel"] * math.sqrt(J)})
        cum += sum(r["m"] for r in at)
    # pipeline modülleriyle uyumlu yapılar
    q_ref = m**2 * R_AIR * T3 / (2 * P3 * g["A_ref"] ** 2)
    dP_diff = dp.get("dP_diffuser_over_P3", 0.015)
    L_pz = gs.get("x_pz_end_mm", 0.45 * pub["FT_l"]) * mm
    geo = dict(g)
    geo.pop("prof")
    geo.update({"dPL_P3": dPL / P3, "dP34_P3": dPL / P3 + dP_diff, "q_ref": q_ref,
                "U_ref": m / (rho3 * g["A_ref"]), "dPL_qref": dPL / q_ref, "PLF": (dPL + dP_diff * P3) / q_ref,
                "L_pz": L_pz, "L_sz": gs.get("x_sz_end_mm", 0.58 * pub["FT_l"]) * mm - L_pz,
                "L_dz": g["L_liner"] - gs.get("x_sz_end_mm", 0.58 * pub["FT_l"]) * mm,
                "V_pz": g["A_liner"] * L_pz, "A_sw_etkin": A_sw_eff, "CdA_toplam": CdA})
    sira = []
    for r in rows:
        sira.append({"ad": r["ad"], "rol": r["rol"], "x": r["x"], "m_toplam": r["m"], "J": r.get("J"),
                     "duvarlar": {r["duvar"]: {"m": r["m"], "n": r["N_hesap"], "d": r["d_mm"] * mm, "Cd": r["Cd"],
                                               "K": r["K"], "alpha": r["alpha"], "A_geo": r["A_geo"],
                                               "Y_max_over_halfH": r.get("Y_max_over_halfH"),
                                               "m_anulus": r["m_anulus"]}}})
    A_an = {"dis": min(r["A_anulus"] for r in rows if r["duvar"] == "dis"),
            "ic": min(r["A_anulus"] for r in rows if r["duvar"] == "ic")}
    empty = {"n": 0, "x": [], "m_yarik": 0.0, "U_yarik": 0.0, "s": 1e-3, "t_dudak": 1e-3}
    holes = {"n_enjektor": g["n_inj"], "U_jet": U_jet, "rho3": rho3, "sira": sira,
             "yariklar": {"dis": dict(empty), "ic": dict(empty)}, "A_anulus": A_an,
             "yan_pay": {"dis": 0.5, "ic": 0.5}, "slot_pitch": g["L_liner"],
             "swirler": {"n": g["n_inj"], "A_etkin": A_sw_eff, "m_toplam": m_sw,
                         "swirl_sayisi": (2 / 3) * (1 - (pub["SW_r_hub"] / pub["SW_r_tip"]) ** 3)
                         / (1 - (pub["SW_r_hub"] / pub["SW_r_tip"]) ** 2) * math.tan(th)}}
    return {"geo": geo, "split": split, "holes": holes, "rows": rows, "profil": g["prof"]}
