"""Çalışma noktası performansı: emisyon (NOx, CO, UHC), yanma verimi, theta, LBO payı.

Tasarım noktası geometrisi sabit tutulur; hava dağılımı oranları (etkin alan oranları) tüm
noktalarda aynı kabul edilir. Basınç kaybı (m sqrt(T)/P)^2 ile ölçeklenir.
"""
from __future__ import annotations

import math

from .. import thermo
from ..common import corr
from .sizing import operating_point, theta_param

R_AIR = 287.05


def evaluate_point(req, fuel, p: dict, dp_op: dict, split: dict, geo: dict) -> dict:
    op = operating_point(fuel, p)
    m, P3, T3 = op["m_air"], op["P3"], op["T3"]
    P_kPa = P3 / 1000.0
    # basınç kaybı ölçekleme
    flow_par = (m * math.sqrt(T3) / P3) / (dp_op["m_air"] * math.sqrt(dp_op["T3"]) / dp_op["P3"])
    dPL_P3 = geo["dPL_P3"] * flow_par**2
    dP34_P3 = geo["dP34_P3"] * flow_par**2
    m_pz = split["f_pz"] * m
    far_pz = op["m_fuel"] / m_pz
    phi_pz = far_pz / fuel.far_stoich
    T_pz = thermo.T_flame(fuel, min(far_pz, 1.6 * fuel.far_stoich), T3, P3)
    T_st = thermo.T_flame(fuel, fuel.far_stoich, T3, P3)
    Vc = geo["V_liner"]
    # buharlaşma hacmi
    ev = corr("evaporation_volume")
    smd = p.get("SMD_m", req["design_options"].get("fuel_SMD_m", ev["SMD_m"]))
    lam = p.get("lambda_eff_m2_s", ev["lambda_eff_m2_s"])
    rho_pz = P3 / (R_AIR * T_pz)
    Ve = min(0.55 * m_pz * smd**2 / (rho_pz * lam), 0.9 * Vc)
    nox = corr("nox_lefebvre")["katsayi"] * P_kPa**1.25 * Vc * math.exp(0.01 * T_st) / (m * T_pz)
    sev = corr("nox_p3t3_severity")
    war = p.get("WAR", 0.0)
    nox_p3t3 = sev["EI_ref"] * (P_kPa / 2965.0) ** 0.4 * math.exp((T3 - 826.0) / 194.0 + (6.29 - 100 * war) / 53.2)
    den = (Vc - Ve) * math.sqrt(dPL_P3) * P_kPa**1.5
    co = corr("co_lefebvre")["katsayi"] * m * T_pz * math.exp(-0.00345 * T_pz) / den
    uhc = corr("uhc_lefebvre")["katsayi"] * m * math.exp(-0.00345 * T_pz) / den
    ineff = (co * 10.1e6 + uhc * fuel.lhv) / (1000.0 * fuel.lhv)
    eta = max(0.0, 1.0 - ineff)
    theta = theta_param(P3, geo["A_ref"], geo["D_ref"], T3, m, max(min(phi_pz, 1.6), 0.4))
    # LBO
    lbo = corr("lbo")
    cal = req.get("calibration", {}).get("lbo")
    A_p = (cal or {}).get("A_prime") or lbo.get("A_prime") or lbo["varsayilan_A_prime"]
    q_lbo = A_p * (split["f_pz"] / geo["V_pz"]) * (m / (P_kPa**1.3 * math.exp(T3 / 300.0))) * \
        (smd**2 / (lam * fuel.lhv))
    return {
        "ad": op["name"], "m_air": m, "P3": P3, "T3": T3, "T4": op["T4"], "FAR": op["FAR"], "m_fuel": op["m_fuel"],
        "phi_pz": phi_pz, "T_pz": T_pz, "T_st": T_st, "dP34_P3": dP34_P3, "dPL_P3": dPL_P3, "V_e": Ve,
        "EI_NOx_lefebvre": nox, "EI_NOx_P3T3": nox_p3t3, "EI_CO": co, "EI_UHC": uhc, "verim": eta,
        "theta": theta, "FAR_LBO": q_lbo, "LBO_payi": op["FAR"] / q_lbo if q_lbo > 0 else float("inf"),
        "LBO_kalibre": bool(cal),
    }


def lto_dp_over_foo(points: list, fuel_flows: dict | None = None) -> dict | None:
    """ICAO LTO çevrimi (%7/30/85/100 itki; süreler 26/4/2.2/0.7 dk) için NOx Dp (g) toplamı.
    Noktaların adları 'idle','approach','climb','takeoff' olmalı. Foo (kN) bilinmiyorsa yalnız Dp döner."""
    times = {"idle": 26 * 60, "approach": 4 * 60, "climb": 2.2 * 60, "takeoff": 0.7 * 60}
    have = {p["ad"]: p for p in points}
    if not all(k in have for k in times):
        return None
    Dp = sum(have[k]["EI_NOx_lefebvre"] * have[k]["m_fuel"] * times[k] for k in times)
    Dp_p3t3 = sum(have[k]["EI_NOx_P3T3"] * have[k]["m_fuel"] * times[k] for k in times)
    return {"Dp_NOx_g_lefebvre": Dp, "Dp_NOx_g_P3T3": Dp_p3t3}
