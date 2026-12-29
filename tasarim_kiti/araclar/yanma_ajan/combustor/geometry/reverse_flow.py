"""Ters akışlı annular yanma odası (turboşaft) geometrisi ve dönüş kanalı hesabı.

Model: alev borusu r_mean çevresinde H yükseklikli, L uzunluklu bir halkadır; gaz alev borusunun sonunda
180° dönerek (merkez hattı eğrilik yarıçapı R_c, kanal yüksekliği H_t) türbine geri akar. Dönüş merkez hattı
r_turn yarıçapındaki bir çember yayıdır. SI birimler. Sabitler combustor/data/reverse_flow.json'dadır
(yaklaşık, doğrulanmalı).
"""
from __future__ import annotations

import math

from ..common import load_data

R_AIR = 287.05


def _k_turn(rc_h: float) -> float:
    c = load_data("reverse_flow.json")["K_donus_180"]
    return c["a"] + c["b"] / rc_h


def reverse_flow(r_mean: float, H: float, L: float, H_t: float, R_c: float, *, r_turn: float | None = None,
                 H_t_exit: float | None = None, m_gas: float | None = None, T4: float | None = None,
                 P4: float | None = None) -> dict:
    """Alan, hacim, yüzey/hacim oranı, eksenel boy ve (debi verilirse) dönüş kanalı basınç kaybı."""
    for ad, v in (("r_mean", r_mean), ("H", H), ("L", L), ("H_t", H_t), ("R_c", R_c)):
        if not v or v <= 0:
            raise ValueError(f"{ad} pozitif olmalı")
    if H >= 2 * r_mean:
        raise ValueError("H, 2·r_mean'den küçük olmalı")
    if R_c <= H_t / 2:
        raise ValueError("R_c > H_t/2 olmalı (iç duvar yarıçapı pozitif)")
    data = load_data("reverse_flow.json")
    r_turn = r_mean if r_turn is None else r_turn
    H_t_exit = H_t if H_t_exit is None else H_t_exit
    r_o, r_i = r_mean + H / 2, r_mean - H / 2

    # Alev borusu
    A_kesit = 2 * math.pi * r_mean * H
    V_liner = A_kesit * L
    S_liner = 2 * math.pi * (r_o + r_i) * L + A_kesit  # dış + iç liner + kubbe (düz halka)
    # Dönüş kanalı (180°, merkez hattı uzunluğu π·R_c)
    s_turn = math.pi * R_c
    A_turn_giris = 2 * math.pi * r_turn * H_t
    V_turn = A_turn_giris * s_turn
    S_turn = 2 * math.pi * r_turn * math.pi * ((R_c + H_t / 2) + (R_c - H_t / 2))
    alan_orani = H_t_exit / H_t

    rc_h = R_c / H_t
    K = _k_turn(rc_h)
    uyarilar = []
    if rc_h < data["Rc_bolu_H_min"]["deger"]:
        uyarilar.append(f"R_c/H_t = {rc_h:.3f} < {data['Rc_bolu_H_min']['deger']}: iç duvarda ayrılma riski")
    ar = data["alan_orani_aralik"]
    if not ar["min"] <= alan_orani <= ar["max"]:
        uyarilar.append(f"dönüş alan oranı {alan_orani:.3f} [{ar['min']}, {ar['max']}] dışında")

    sonuc = {
        "girdi": {"r_mean": r_mean, "H": H, "L": L, "H_t": H_t, "R_c": R_c, "r_turn": r_turn, "H_t_exit": H_t_exit},
        "alev_borusu": {"r_dis": r_o, "r_ic": r_i, "kesit_alani_m2": A_kesit, "hacim_m3": V_liner,
                        "sicak_yuzey_m2": S_liner, "S_bolu_V_1_m": S_liner / V_liner},
        "donus_kanali": {"merkez_hatti_uzunlugu_m": s_turn, "giris_alani_m2": A_turn_giris, "hacim_m3": V_turn,
                         "sicak_yuzey_m2": S_turn, "Rc_bolu_Ht": rc_h, "alan_orani": alan_orani,
                         "K_kayip": K, "K_durum": data["K_donus_180"]["durum"]},
        "toplam": {"hacim_m3": V_liner + V_turn, "sicak_yuzey_m2": S_liner + S_turn,
                   "S_bolu_V_1_m": (S_liner + S_turn) / (V_liner + V_turn),
                   "donus_yuzey_payi": S_turn / (S_liner + S_turn),
                   "eksenel_boy_m": L + R_c + H_t / 2},
        "uyarilar": uyarilar,
        "notlar": ["Dönüş kanalı duvarları da sıcak gazla temas eder: soğutma havası ihtiyacı düz akışlı odaya göre "
                   "artar (toplam yüzey/hacim).", "K yaklaşık bir bağıntıdır; dönüş kaybı CFD ile doğrulanmalı."],
    }
    if m_gas is not None:
        if not (T4 and P4) or m_gas <= 0:
            raise ValueError("debi verilince T4 ve P4 de pozitif verilmeli")
        rho = P4 / (R_AIR * T4)
        U = m_gas / (rho * A_turn_giris)
        q = 0.5 * rho * U * U
        dP = K * q
        sonuc["donus_kanali"].update({"rho_kg_m3": rho, "U_giris_m_s": U, "q_Pa": q, "dP_Pa": dP, "dP_bolu_P4": dP / P4,
                                      "U_cikis_m_s": U / alan_orani})
    return sonuc
