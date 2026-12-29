"""Liner delikleri, swirler ve film yarıkları: debi dağılımı, Cd (Kaddah), jet nüfuzu (Norster),
karışım aralığı (Holdeman), delik çapları.
"""
from __future__ import annotations

import math

from .. import thermo
from ..common import corr

R_AIR = 287.05


def kaddah_cd(K: float, alpha: float, plunged: bool = False) -> float:
    c = corr("kaddah_cd")["katsayi_dalmis_delik" if plunged else "katsayi_duz_delik"]
    den = 4 * K**2 - K * (2 - alpha) ** 2
    if K <= 1 or den <= 0:
        return 0.6
    return min(c * (K - 1) / math.sqrt(den), 0.95)


def _round_to_multiple(n: float, base: int) -> int:
    return max(base, int(round(n / base)) * base)


def layout(req: dict, fuel: thermo.Fuel, op: dict, split: dict, geo: dict) -> dict:
    """Delik sıraları, film yarıkları ve swirler boyutları."""
    opts = req["design_options"]
    m, P3, T3 = op["m_air"], op["P3"], op["T3"]
    rho3 = P3 / (R_AIR * T3)
    dPL = geo["dPL_P3"] * P3
    P_liner = P3 * (1 - geo["dP34_P3"])
    H = geo["H_liner"]
    r_lo, r_li, r_co, r_ci = geo["r_liner_outer"], geo["r_liner_inner"], geo["r_casing_outer"], geo["r_casing_inner"]
    A_L = geo["A_liner"]
    A_an = {"dis": math.pi * (r_co**2 - r_lo**2), "ic": math.pi * (r_li**2 - r_ci**2)}
    r_wall = {"dis": r_lo, "ic": r_li}
    side_frac = {"dis": r_lo / (r_lo + r_li), "ic": r_li / (r_lo + r_li)}
    U_jet = math.sqrt(2 * dPL / rho3)

    # Enjektör sayısı
    n_inj = opts.get("n_injectors") or max(8, int(round(2 * math.pi * geo["r_mean"] / (opts["injector_spacing_over_H"] * H))))

    # ---- Film yarıkları (her iki duvar)
    L = geo["L_liner"]
    if opts.get("cooling_type") == "effusion":
        # efüzyon: soğutma havası liner boyunca dağılmış kabul edilir (20 sanal sıra)
        pitch = L / 20.0
    else:
        pitch = opts.get("slot_pitch_m") or 0.5 * H
    n_slots = max(2, int(math.ceil((L - 0.5 * pitch) / pitch)) + 1)
    slot_x = [i * pitch for i in range(n_slots)]

    # ---- Delik sıraları (eksenel konumlar)
    x_p = opts["primary_hole_rows_position_over_Lpz"] * geo["L_pz"]
    x_s = geo["L_pz"] + 0.5 * geo["L_sz"]
    n_dil = max(1, int(opts.get("dilution_rows", 1)))
    x_d0 = geo["L_pz"] + geo["L_sz"] + 0.15 * geo["L_dz"]
    rows_def = [("birincil", x_p, split["f_primary_jets"])]
    if split["f_sz"] > 1e-4:
        rows_def.append(("ikincil", x_s, split["f_sz"]))
    for i in range(n_dil):
        rows_def.append((f"seyreltme{i + 1}" if n_dil > 1 else "seyreltme",
                         x_d0 + i * 0.35 * geo["L_dz"], split["f_dz"] / n_dil))

    # Çıkış noktaları listesi (eksenel sırayla) -> anülüs debisinin aşağı akış birikimi
    outlets = {s: [] for s in ("dis", "ic")}
    m_slot_total = split["f_cool"] * m
    for s in ("dis", "ic"):
        for x in slot_x:
            outlets[s].append(("yarik", x, m_slot_total * side_frac[s] / n_slots))
        for name, x, f in rows_def:
            outlets[s].append((name, x, f * m * side_frac[s]))
        outlets[s].sort(key=lambda t: t[1])

    def m_annulus_upstream(side, x):
        return sum(mm for (_, xx, mm) in outlets[side] if xx >= x - 1e-12)

    # Gaz sıcaklığı bölge bazında (J hesabı için)
    def T_zone(name):
        if name == "birincil":
            return thermo.T_flame(fuel, min(split["phi_pz"], 1.6) * fuel.far_stoich, T3, P3)
        if name == "ikincil":
            return thermo.T_flame(fuel, op["m_fuel"] / (split["f_pz"] * m), T3, P3)
        return thermo.T_flame(fuel, op["m_fuel"] / ((split["f_pz"] + split["f_sz"]) * m), T3, P3)

    hold = corr("holdeman_mixing")
    rows = []
    cum_liner = split["f_dome_swirler"] * m + op["m_fuel"]
    for name, x, f in rows_def:
        # çapraz akış: önceki tüm girişler + bu konuma kadarki yarıklar
        m_slots_before = m_slot_total * sum(1 for xs in slot_x if xs < x) / n_slots
        m_cross = cum_liner + m_slots_before
        Tg = T_zone(name)
        rho_g = P_liner / (R_AIR * Tg)
        U_g = m_cross / (rho_g * A_L)
        J = rho3 * U_jet**2 / (rho_g * U_g**2)
        row = {"ad": name, "x": x, "f_hava": f, "m_toplam": f * m, "J": J, "T_capraz": Tg, "U_capraz": U_g,
               "U_jet": U_jet, "duvarlar": {}}
        for s in ("dis", "ic"):
            m_h = f * m * side_frac[s]
            m_an = m_annulus_upstream(s, x)
            q_an = m_an**2 / (2 * rho3 * A_an[s] ** 2)
            K = 1 + dPL / q_an
            alpha = m_h / m_an
            Cd = kaddah_cd(K, alpha, opts.get("hole_type") == "plunged")
            A_geo = m_h / (Cd * math.sqrt(2 * rho3 * dPL))
            if name == "birincil":
                # enjektör başına delik sayısı: karşılıklı jetlerin orta düzleme ulaşması (Y/(H/2) ~ 1) hedeflenir
                best = None
                for k in range(1, 9):
                    n_try = k * n_inj
                    d_try = math.sqrt(4 * A_geo / (math.pi * n_try))
                    y = corr("jet_penetration")["katsayi"] * d_try * math.sqrt(Cd) * math.sqrt(J) / (H / 2)
                    if best is None or abs(y - opts.get("primary_penetration_target", 1.0)) < best[0]:
                        best = (abs(y - opts.get("primary_penetration_target", 1.0)), n_try)
                n = best[1]
            else:
                S = hold["C_karsilikli_hizali"] * H / math.sqrt(J)
                n = _round_to_multiple(2 * math.pi * r_wall[s] / S, n_inj)
            d = math.sqrt(4 * A_geo / (math.pi * n))
            dj = d * math.sqrt(Cd)
            Ymax = corr("jet_penetration")["katsayi"] * dj * math.sqrt(J)
            row["duvarlar"][s] = {"m": m_h, "m_anulus": m_an, "q_anulus": q_an, "K": K, "alpha": alpha, "Cd": Cd,
                                  "A_geo": A_geo, "n": n, "d": d, "d_jet": dj, "Y_max": Ymax,
                                  "Y_max_over_halfH": Ymax / (H / 2),
                                  "S_over_H": 2 * math.pi * r_wall[s] / n / H}
        rows.append(row)
        cum_liner += f * m

    # ---- Yarık geometrisi
    s_h = opts["slot_height_m"]
    slots = {}
    for s in ("dis", "ic"):
        m_slot = m_slot_total * side_frac[s] / n_slots
        U_s = m_slot / (rho3 * 2 * math.pi * r_wall[s] * s_h)
        slots[s] = {"n": n_slots, "x": slot_x, "m_yarik": m_slot, "U_yarik": U_s, "s": s_h,
                    "t_dudak": opts["slot_lip_thickness_m"]}

    # ---- Swirler (kubbe)
    sw = swirler(m * split["f_dome_swirler"] / n_inj, rho3, dPL, opts)
    sw["n"] = n_inj
    sw["D_dis_over_H"] = sw["D_dis"] / H
    sw["aralik_over_D"] = 2 * math.pi * geo["r_mean"] / n_inj / sw["D_dis"]

    return {"n_enjektor": n_inj, "U_jet": U_jet, "rho3": rho3, "sira": rows, "yariklar": slots, "swirler": sw,
            "A_anulus": A_an, "yan_pay": side_frac, "slot_pitch": pitch}


def swirler(m_sw: float, rho3: float, dP: float, opts: dict) -> dict:
    """Eksenel kanatlı swirler: etkin alan -> geometrik alan, swirl sayısı."""
    th = math.radians(opts["swirler_vane_angle_deg"])
    hr = opts["swirler_hub_ratio"]
    Cd = corr("swirler")["Cd_swirler"]
    A_eff = m_sw / math.sqrt(2 * rho3 * dP)
    A_ann = A_eff / (Cd * math.cos(th))
    D_o = math.sqrt(4 * A_ann / (math.pi * (1 - hr**2)))
    S = (2 / 3) * (1 - hr**3) / (1 - hr**2) * math.tan(th)
    return {"m_her_biri": m_sw, "A_etkin": A_eff, "A_anulus": A_ann, "D_dis": D_o, "D_gobek": hr * D_o,
            "kanat_acisi_deg": opts["swirler_vane_angle_deg"], "swirl_sayisi": S}
