"""Liner duvar sıcaklığı: ışınım + taşınım dengesi (Lefebvre), film yarığı soğutması, isteğe bağlı TBC.

Her eksenel istasyonda, her duvar (dış/iç) için:
    R1 + C1 = q = (T_s - T_w1) k_tbc/t_tbc = (T_w1 - T_w2) k_w/t_w = R2 + C2
çözülür. T_s: sıcak yüz (TBC varsa TBC yüzeyi), T_w1: metal sıcak yüz, T_w2: metal soğuk yüz.

Genişletme noktası: `film_effectiveness` yerine efüzyon / çarpmalı-efüzyon modeli eklenebilir
(design_options.cooling_type).
"""
from __future__ import annotations

import math

from .. import thermo
from ..common import bisect, corr
from ..mech.materials import Material

SIGMA = 5.670374e-8
R_AIR = 287.05


def film_effectiveness(m_blow: float, mu_ratio: float, x_over_s: float, t_over_s: float) -> float:
    x_over_s = max(x_over_s, 1.0)
    if m_blow < 1.3:
        eta = 1.10 * max(m_blow, 0.05) ** 0.65 * mu_ratio**0.15 * x_over_s**-0.2 * t_over_s**-0.2
    else:
        eta = 1.28 * mu_ratio**0.15 * x_over_s**-0.2 * t_over_s**-0.2
    return max(0.0, min(eta, 1.0))


def gas_emissivity(P_kPa: float, lum: float, q_far: float, l_b: float, Tg: float) -> float:
    return 1.0 - math.exp(-290.0 * P_kPa * lum * math.sqrt(max(q_far, 0.0) * l_b) * Tg**-1.5)


def gas_temperature_profile(fuel, op, split, geo, holes, x: float) -> tuple[float, float]:
    """(T_g, yerel FAR) — bölgeler arası 0.3H boyunca doğrusal karışım geçişi."""
    m, T3 = op["m_air"], op["T3"]
    mf = op["m_fuel"]
    H = geo["H_liner"]
    rows = holes["sira"]
    # birincil bölge
    stages = [(0.0, split["f_pz"] * m)]
    cum = split["f_pz"] * m
    slots = holes["yariklar"]["dis"]["x"]
    m_slot_all = split["f_cool"] * m / len(slots) if slots else 0.0
    for row in rows:
        if row.get("rol", row["ad"]) == "birincil":
            continue
        cum += row["m_toplam"]
        # film havası bir sonraki jet sırasında çekirdek akışa karışmış kabul edilir
        film = m_slot_all * sum(1 for xs in slots if xs < row["x"])
        stages.append((row["x"], cum + film))
    # çıkışa doğru tüm hava karışır -> T4
    stages.append((0.85 * geo["L_liner"], m))
    T_list = []
    for xs, air in stages:
        far = mf / air
        if xs == 0.0:
            far = min(split["phi_pz"], 1.6) * fuel.far_stoich
        T_list.append((xs, thermo.T_flame(fuel, far, T3, op["P3"]), far))
    # konuma göre enterpolasyon
    Tg, fq = T_list[0][1], T_list[0][2]
    for i in range(1, len(T_list)):
        xs, Ti, fi = T_list[i]
        if x >= xs:
            t = min(1.0, (x - xs) / (0.3 * H))
            Tg = T_list[i - 1][1] + t * (Ti - T_list[i - 1][1]) if t < 1 else Ti
            fq = fi if t >= 1 else T_list[i - 1][2] + t * (fi - T_list[i - 1][2])
    return Tg, fq


def wall_temperatures(req, fuel, op, split, geo, holes, n_stations: int = 60) -> dict:
    opts = req["design_options"]
    mat = Material(req["materials"]["liner"])
    rad = corr("radiation")
    eps_w, eps_c = rad["eps_wall"], rad["eps_casing"]
    P3, T3, m = op["P3"], op["T3"], op["m_air"]
    P_L = P3 * (1 - geo["dP34_P3"])
    H = geo["H_liner"]
    l_b = rad["beam_length_factor"] * H / 2
    lum = 336.0 / fuel.H_pct**2
    t_w = opts["liner_thickness_m"]
    t_tbc = opts.get("tbc_thickness_m") or 0.0
    k_tbc = 1.2
    if t_tbc > 0 and req["materials"].get("tbc"):
        from ..common import load_data
        k_tbc = load_data("materials.json")[req["materials"]["tbc"]]["k_const"]
    rho3 = P3 / (R_AIR * T3)
    L = geo["L_liner"]
    radii = {"dis": (geo["r_liner_outer"], geo["r_casing_outer"]), "ic": (geo["r_liner_inner"], geo["r_casing_inner"])}
    out = {"x": [], "T_gaz": [], "dis": {}, "ic": {}}
    for s in ("dis", "ic"):
        out[s] = {"T_w1": [], "T_w2": [], "T_yuzey": [], "eta_film": [], "q": [], "blowing_m": []}
    xs_list = [L * (i + 0.5) / n_stations for i in range(n_stations)]
    for x in xs_list:
        Tg, fq = gas_temperature_profile(fuel, op, split, geo, holes, x)
        out["x"].append(x)
        out["T_gaz"].append(Tg)
        rho_g = P_L / (R_AIR * Tg)
        # liner içi kümülatif debi (yaklaşık): x'e kadar giren tüm hava + yakıt
        m_in = split["f_dome_swirler"] * m + op["m_fuel"]
        for row in holes["sira"]:
            if row["x"] <= x:
                m_in += row["m_toplam"]
        sl = holes["yariklar"]["dis"]
        if sl["n"]:
            m_in += split["f_cool"] * m * sum(1 for xx in sl["x"] if xx <= x) / sl["n"]
        U_g = m_in / (rho_g * geo["A_liner"])
        eps_g = gas_emissivity(P_L / 1000.0, lum, fq, l_b, Tg)
        for s in ("dis", "ic"):
            r_w, r_c = radii[s]
            slot = holes["yariklar"][s]
            no_film = opts.get("cooling_type") == "none" or not slot["n"]
            if no_film:
                dx, U_s, mblow, eta, T_wad = 1.0, 0.0, 0.0, 0.0, Tg
            else:
                x_up = max([xx for xx in slot["x"] if xx <= x], default=0.0)
                dx = max(x - x_up, slot["s"])
                U_s = slot["U_yarik"]
                mblow = rho3 * U_s / (rho_g * U_g)
                eta = film_effectiveness(mblow, thermo.mu_air(T3) / thermo.mu_air(Tg), dx / slot["s"],
                                         slot["t_dudak"] / slot["s"])
                T_wad = Tg - eta * (Tg - T3)
            # anülüs taşınımı
            m_an = sum(mm for (mm, xx) in _annulus_outlets(holes, s, split, m) if xx >= x)
            A_an = holes["A_anulus"][s]
            D_h = 2 * abs(r_c - r_w)
            Re_x = rho3 * U_s * dx / thermo.mu_air(T3)
            Z = eps_w * eps_c / (eps_c + eps_w * (1 - eps_c) * (r_w / r_c))

            def R1(Ts):
                return 0.5 * SIGMA * (1 + eps_w) * eps_g * Tg**1.5 * (Tg**2.5 - Ts**2.5)

            def C1(Ts):
                if no_film:  # film yok: tam gelişmiş iç akış taşınımı (Lefebvre, C1 = 0.020 k/D^0.2 (m/A mu)^0.8 dT)
                    return 0.020 * thermo.k_air(Tg) / H**0.2 * (m_in / (geo["A_liner"] * thermo.mu_air(Tg))) ** 0.8 * (Tg - Ts)
                Tf = 0.5 * (T_wad + T3)
                return 0.069 * thermo.k_air(Tf) / dx * Re_x**0.7 * (T_wad - Ts)

            def R2C2(Tw2):
                C2 = 0.020 * thermo.k_air(T3) / D_h**0.2 * (m_an / (A_an * thermo.mu_air(T3))) ** 0.8 * (Tw2 - T3)
                return Z * SIGMA * (Tw2**4 - T3**4) + C2

            def solve_for(Tw2):
                q = R2C2(Tw2)
                kw = mat.k(Tw2 + 50.0)
                Tw1 = Tw2 + q * t_w / kw
                Ts = Tw1 + q * t_tbc / k_tbc if t_tbc > 0 else Tw1
                return q, Tw1, Ts

            def resid(Tw2):
                q, Tw1, Ts = solve_for(Tw2)
                return R1(Ts) + C1(Ts) - q
            if opts.get("cooling_type") == "effusion":
                q, Tw1, Tw2, Ts, eta = _effusion_station(req, op, geo, holes, s, Tg, rho_g, U_g, R1, R2C2, mat,
                                                         t_w, t_tbc, k_tbc, split, m)
                mblow = (split["f_cool"] * m * holes["yan_pay"][s]) / (2 * math.pi * r_w * L) / (rho_g * U_g)
            else:
                try:
                    Tw2 = bisect(resid, T3 + 1e-3, Tg, tol=1e-3)
                except ValueError:
                    Tw2 = T3
                q, Tw1, Ts = solve_for(Tw2)
            o = out[s]
            o["T_w1"].append(Tw1)
            o["T_w2"].append(Tw2)
            o["T_yuzey"].append(Ts)
            o["eta_film"].append(eta)
            o["q"].append(q)
            o["blowing_m"].append(mblow)
    for s in ("dis", "ic"):
        out[s]["T_w1_max"] = max(out[s]["T_w1"])
        out[s]["x_T_max"] = out["x"][out[s]["T_w1"].index(out[s]["T_w1_max"])]
        out[s]["dT_duvar_max"] = max(a - b for a, b in zip(out[s]["T_w1"], out[s]["T_w2"]))
    out["T_metal_max"] = max(out["dis"]["T_w1_max"], out["ic"]["T_w1_max"])
    out["blowing_aralik"] = [min(out["dis"]["blowing_m"] + out["ic"]["blowing_m"]),
                             max(out["dis"]["blowing_m"] + out["ic"]["blowing_m"])]
    return out


def _effusion_station(req, op, geo, holes, side, Tg, rho_g, U_g, R1, R2C2, mat, t_w, t_tbc, k_tbc, split, m):
    """Basitleştirilmiş efüzyon (tam kaplama) modeli — terleme (transpiration) benzetimi:

        R1(T_s) + h0 * B/(exp(B)-1) * (T_g - T_s)  =  q  =  eta_h * G cp (T_w2 - T3) + R2 + C2
        B = F_b * G cp / h0     (F_b: ayrık delik düzeltmesi, varsayılan 0.4)
        h0: sıcak taraf, Dittus-Boelter (D_h = 2H) x h_aug (varsayılan 2.5)
        eta_h: delik içi ısı geçiş etkinliği (varsayılan 0.5)

    Kalibrasyon: design_options.effusion_Fb, effusion_eta_hole, effusion_h_aug (test/CFD ile). Ayrıntı: docs/yontemler.md.
    """
    opts = req["design_options"]
    T3 = op["T3"]
    L = geo["L_liner"]
    r_w = geo["r_liner_outer"] if side == "dis" else geo["r_liner_inner"]
    G = split["f_cool"] * m * holes["yan_pay"][side] / (2 * math.pi * r_w * L)
    cp = thermo.mix_cp_mass(thermo.AIR, T3)
    D_h = 2 * geo["H_liner"]
    mu_g = thermo.mu_air(Tg)
    Re = rho_g * U_g * D_h / mu_g
    h_aug = opts.get("effusion_h_aug", 2.5)  # yanma odası türbülansı/swirl ile sıcak taraf artışı
    h0 = h_aug * 0.023 * thermo.k_air(Tg) / D_h * Re**0.8 * 0.7**0.4
    Fb = opts.get("effusion_Fb", 0.4)
    eta_h = opts.get("effusion_eta_hole", 0.5)
    B = Fb * G * cp / h0
    hb = h0 * (B / math.expm1(B) if B > 1e-9 else 1.0)

    def out_flux(Tw2):
        return eta_h * G * cp * (Tw2 - T3) + R2C2(Tw2)

    def state(Tw2):
        q = out_flux(Tw2)
        Tw1 = Tw2 + q * t_w / mat.k(Tw2 + 30.0)
        Ts = Tw1 + q * t_tbc / k_tbc if t_tbc > 0 else Tw1
        return q, Tw1, Ts

    def resid(Tw2):
        q, Tw1, Ts = state(Tw2)
        return R1(Ts) + hb * (Tg - Ts) - q
    try:
        Tw2 = bisect(resid, T3 + 1e-3, Tg, tol=1e-3)
    except ValueError:
        Tw2 = T3
    q, Tw1, Ts = state(Tw2)
    eta_equiv = (Tg - Ts) / (Tg - T3)
    return q, Tw1, Tw2, Ts, eta_equiv


def _annulus_outlets(holes, side, split, m):
    sl = holes["yariklar"][side]
    res = [(sl["m_yarik"], xx) for xx in sl["x"]]
    for row in holes["sira"]:
        if side in row["duvarlar"]:
            res.append((row["duvarlar"][side]["m"], row["x"]))
    return res
