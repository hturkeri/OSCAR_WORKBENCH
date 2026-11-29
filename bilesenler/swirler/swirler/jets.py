"""
Yanma odası (liner) jet delikleri: geometri tanımı, ön boyutlandırma ve kontroller.

Koordinatlar swirler ile aynıdır (+x akış yönü, mm). Kubbe = swirl cup çıkış düzlemi (x = x_fe);
delik eksenel konumu kubbeden ölçülür. Bu modül OpenCASCADE'e bağımlı değildir.

Bağıntılar
----------
  Delik debisi           ṁ_j = C_d · N·πd²/4 · √(2 ρ3 ΔP)      (swirler ile aynı ΔP: plenum → oda)
  İdeal jet hızı          U_j = √(2ΔP/ρ3)
  Çapraz akış             U_g = ṁ_memba / (ρ_g A_L),  ṁ_memba = swirler + memba sıraları
  Momentum akı oranı      J = ρ3 U_j² / (ρ_g U_g²)
  Penetrasyon (Norster)   Y_max = 1.15 · d_j · √J · sin δ,   d_j = d·√C_d      (Lefebvre & Ballal)
  Holdeman — silindirik   C = π√(2J)/n,  optimum C ≈ 2.5  →  n_opt = π√(2J)/2.5  (Holdeman vd. 1996)
  Holdeman — kare/dikdörtgen, karşılıklı hizalı sıralar
                          C = (S/H)·√J,  optimum C ≈ 1.25 (tek taraflı 2.5'in yarısı)
  C optimumun 2 katından büyükse aşırı, yarısından küçükse yetersiz penetrasyon (Holdeman vd. 1996).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Tuple

import numpy as np

from .params import Params

DEG = math.pi / 180.0
R_AIR = 287.05
EX = np.array([1.0, 0.0, 0.0])
C_OPT_CAN = 2.5
C_OPT_OPPOSED = 1.25


@dataclass
class JetHole:
    row: int
    c: np.ndarray  # iç duvar üzerindeki delik merkezi
    n: np.ndarray  # duvarın dışa normali
    u: np.ndarray  # delik ekseni (dışa/membaya doğru birim vektör; jet yönü = −u)
    d: float
    delta: float  # rad
    s: float = 0.0  # kare odada duvar boyunca yanal konum
    h0: float = 0.0  # delik merkezinin n yönünde eksenden uzaklığı (iç yüzey)
    tn: float = 0.0  # liner etinin n yönündeki kalınlığı


@dataclass
class JetRow:
    k: int
    n: int
    d: float
    x_rel: float
    x_abs: float
    delta: float
    phase: float
    holes: List[JetHole] = field(default_factory=list)


def chamber_geom(p: Params) -> Tuple[bool, float, float, float]:
    """(kare_mı, iç yarı-genişlik/yarıçap H, kesit alanı A_L [mm²], D_L)."""
    square = p.cfd_chamber_shape == "square"
    size = p.cfd_chamber_size
    H = 0.5 * size
    A = size ** 2 if square else math.pi * size ** 2 / 4.0
    return square, H, A, size


def liner_outer_extent(p: Params) -> float:
    """Liner dış yüzeyinin eksenden en uzak noktası (kare için köşe)."""
    square, H, _, _ = chamber_geom(p)
    t = p.liner_t
    return (H + t) * math.sqrt(2.0) if square else H + t


def jets_active(p: Params) -> bool:
    return bool(p.get("jet_enable", False)) and bool(p.cfd_chamber) and any(
        p.get(f"jet{k}_on", False) for k in (1, 2))


def jet_rows(p: Params, x_fe: float) -> List[JetRow]:
    if not p.get("jet_enable", False):
        return []
    square, H, _, _ = chamber_geom(p)
    rows = []
    for k in (1, 2):
        if not p.get(f"jet{k}_on", False):
            continue
        N = int(p[f"jet{k}_n"])
        d = float(p[f"jet{k}_d"])
        x_rel = float(p[f"jet{k}_x"])
        delta = float(p[f"jet{k}_angle"]) * DEG
        phase = float(p[f"jet{k}_phase"]) * DEG
        row = JetRow(k, N, d, x_rel, x_fe + x_rel, delta, phase)
        t = p.liner_t
        if square:
            # kare kesit: delikler yalnız duvar düzlemlerinde, her duvara N/4 adet eşit aralıklı;
            # köşelerde delik yoktur (en dıştaki delik köşeden yarım aralık içeride)
            m = max(N // 4, 1)
            normals = [np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0]),
                       np.array([0.0, -1.0, 0.0]), np.array([0.0, 0.0, -1.0])]
            for nvec in normals:
                lat = np.cross(EX, nvec)
                for j in range(m):
                    s = -H + (j + 0.5) * (2.0 * H / m)
                    c = row.x_abs * EX + H * nvec + s * lat
                    row.holes.append(_hole(k, c, nvec, d, delta, s, H, t))
        else:
            for i in range(N):
                th = phase + 2.0 * math.pi * i / N
                nvec = np.array([0.0, math.cos(th), math.sin(th)])
                c = row.x_abs * EX + H * nvec
                row.holes.append(_hole(k, c, nvec, d, delta, 0.0, H, t))
        rows.append(row)
    return rows


def _hole(k, c, nvec, d, delta, s, h0, tn) -> JetHole:
    u = -math.cos(delta) * EX + math.sin(delta) * nvec
    return JetHole(k, c, nvec, u / np.linalg.norm(u), d, delta, s, h0, tn)


def hole_cylinder(h: JetHole, p: Params) -> Tuple[np.ndarray, np.ndarray, float, np.ndarray]:
    """Delik katısı için (başlangıç noktası O, eksen u, uzunluk L, uç merkezi E).

    Silindir odanın içinden (e_in kadar) başlar, liner etini geçer; borucuk modunda liner dışına
    L_s kadar, annulus modunda e_out kadar uzanır.
    """
    sd = max(math.sin(h.delta), 1e-6)
    cot = math.cos(h.delta) / sd
    e_in = 0.3 + 0.5 * h.d * cot + h.d ** 2 / (8.0 * h.h0)
    if p.jet_feed == "stub":
        L_out = (h.tn + p.jet_stub_l) / sd
    else:
        L_out = h.tn / sd + 0.3 + 0.5 * h.d * cot
    O = h.c - e_in * h.u
    E = h.c + L_out * h.u
    return O, h.u, e_in + L_out, E


def hole_x_range(h: JetHole, p: Params) -> Tuple[float, float]:
    O, u, L, E = hole_cylinder(h, p)
    rim = 0.5 * h.d * math.sin(h.delta)
    # yalnız liner etinin içindeki kısım dome/çıkışla çakışabilir; borucuğun dış kısmı oda dışındadır
    sd = max(math.sin(h.delta), 1e-6)
    E_wall = h.c + (h.tn / sd) * u
    xs = [O[0], E_wall[0]]
    return min(xs) - rim, max(xs) + rim


def hole_end_radius(h: JetHole, p: Params) -> float:
    """Delik silindiri ucunun eksenden en uzak noktası (annulus gövde kontrolü için)."""
    O, u, L, E = hole_cylinder(h, p)
    rad = float(E @ h.n) + 0.5 * h.d * math.cos(h.delta)
    return math.hypot(rad, abs(h.s) + 0.5 * h.d)


# --------------------------------------------------------------------------------------
# Kontroller ve hesaplar
# --------------------------------------------------------------------------------------
def check_jets(p: Params, st, rep) -> None:
    if not p.get("jet_enable", False):
        return
    if not p.cfd_chamber:
        rep.err("Jet delikleri için 'CFD alanı / çıktı → Yanma odası ekle' açık olmalı.")
        return
    if not (p.jet1_on or p.jet2_on):
        rep.warn("Jet delikleri açık ama hiçbir delik sırası etkin değil.")
        return
    square, H, _, _ = chamber_geom(p)
    if p.jet_feed == "annulus":
        if not p.cfd_plenum:
            rep.err("Annulus beslemesi için 'Giriş plenumu ekle' açık olmalı (plenum gövdeye uzatılır).")
        need = liner_outer_extent(p) + 1.0
        if p.cfd_plenum_r < need:
            rep.err(f"Annulus için plenum (gövde) yarıçapı en az {need:.1f} mm olmalı "
                    f"(liner dış {'köşesi' if square else 'yüzeyi'} + 1 mm).")
    rows = jet_rows(p, st.x_fe)
    ranges = {}
    for row in rows:
        nm = f"{row.k}. sıra"
        if square and row.n % 4:
            rep.err(f"{nm}: kare odada delik sayısı 4'ün katı olmalı (N = {row.n}).")
            continue
        elif square:
            m = row.n // 4
            S = 2.0 * H / m
            if S < row.d + 0.5:
                rep.err(f"{nm}: delikler duvar boyunca çakışıyor (aralık {S:.2f} mm < d + 0.5).")
            corner_gap = 0.5 * S - 0.5 * row.d  # en dıştaki delik kenarı → yan duvar iç yüzeyi
            need = max(0.5 * row.d, 1.0)
            if corner_gap < need:
                rep.err(f"{nm}: delik köşeye çok yakın — kenarı ile yan duvar arası {corner_gap:.2f} mm "
                        f"< {need:.2f} mm (en az bir delik yarıçapı / 1 mm). Kare kesitte köşelere delik "
                        "açılmaz; duvar başına delik sayısını azaltın veya çapı küçültün.")
        else:
            pitch = 2.0 * math.pi * H / row.n
            if pitch < row.d + 0.5:
                rep.err(f"{nm}: delikler çevresel olarak çakışıyor (adım {pitch:.2f} mm < d + 0.5).")
        if row.d > 2 * H * 0.8:
            rep.err(f"{nm}: delik çapı oda boyutuna göre çok büyük.")
        x0 = min(hole_x_range(h, p)[0] for h in row.holes)
        x1 = max(hole_x_range(h, p)[1] for h in row.holes)
        ranges[row.k] = (x0, x1)
        if x0 < st.x_fe + 0.3:
            rep.err(f"{nm}: delik kubbeye (oda başlangıcına) çok yakın — eksenel konumu artırın.")
        if x1 > st.x_out - 0.3:
            rep.err(f"{nm}: delik oda çıkışına taşıyor — eksenel konumu azaltın veya odayı uzatın.")
        if p.jet_feed == "stub" and p.cfd_plenum:
            xs = []
            for h in row.holes:
                O, u, L, E = hole_cylinder(h, p)
                xs.append(min(O[0], E[0]) - 0.5 * h.d * math.sin(h.delta))
            if min(xs) < st.x_aft + 0.3:
                rep.err(f"{nm}: eğik borucuk memba yönünde plenuma uzanıyor — jet açısını 90°'ye yaklaştırın, "
                        "borucuğu kısaltın veya sırayı aşağı akıma taşıyın.")
        if p.jet_feed == "annulus" and p.cfd_plenum:
            rmax = max(hole_end_radius(h, p) for h in row.holes)
            if rmax > p.cfd_plenum_r - 0.2:
                rep.err(f"{nm}: delik ucu gövdeye (plenum yarıçapı) değiyor; annulus aralığını artırın.")
        if p.liner_t / row.d > 1.0:
            rep.info(f"{nm}: t_L/d = {p.liner_t / row.d:.2f} > 1 — delik kısa bir boru gibi davranır, "
                     "C_d düşebilir (Holdeman deneyleri t/d < 0.25).")
    if 1 in ranges and 2 in ranges:
        (a0, a1), (b0, b1) = ranges[1], ranges[2]
        if a0 < b1 + 0.3 and b0 < a1 + 0.3:
            rep.err("1. ve 2. sıra delikleri eksenel olarak çakışıyor — konumları ayırın.")


def evaluate_jets(p: Params, st, rep, m_swirl: float, rho3: float, dP: float) -> None:
    """Jet sıralarının debisi, J, penetrasyon ve Holdeman parametresi (rep'e ekler)."""
    if not jets_active(p):
        return
    square, H, A_L, D_L = chamber_geom(p)
    rows = sorted(jet_rows(p, st.x_fe), key=lambda r: r.x_rel)
    if not rows:
        return
    mm2 = 1e-6
    G = math.sqrt(2.0 * rho3 * dP)
    Uj = math.sqrt(2.0 * dP / rho3)
    rho_g = p.op_p3 * 1e3 / (R_AIR * p.jet_tg)
    g = "Yanma odası jetleri"
    rep.add("D_L", "Oda boyutu D_L (kenar / çap)", D_L, "mm", "{:.1f}", group=g)
    rep.add("A_L", "Oda kesit alanı A_L", A_L, "mm²", "{:.0f}", group=g)
    rep.add("rho_g", "Çapraz akış yoğunluğu ρ_g", rho_g, "kg/m³", "{:.4f}", group=g)
    m_up = m_swirl
    flows = []
    for row in rows:
        k = row.k
        A = row.n * math.pi * row.d ** 2 / 4.0
        mj = p.jet_cd * A * mm2 * G
        Ug = m_up / (rho_g * A_L * mm2) if m_up > 0 else float("nan")
        J = rho3 * Uj ** 2 / (rho_g * Ug ** 2) if m_up > 0 else float("nan")
        dj = row.d * math.sqrt(p.jet_cd)
        Ymax = 1.15 * dj * math.sqrt(J) * math.sin(row.delta)
        H_pen = row.holes[0].h0 if row.holes else H  # delikten eksene uzaklık
        lbl = "Primer" if k == 1 else "Seyreltme"
        pre = f"{k}. sıra ({lbl}) — "
        rep.add(f"jet{k}_xD", pre + "x / D_L", row.x_rel / D_L, "", "{:.2f}", group=g)
        rep.add(f"jet{k}_A", pre + "delik alanı N·πd²/4", A, "mm²", "{:.1f}", group=g)
        rep.add(f"jet{k}_m", pre + "debi ṁ_j", mj * 1e3, "g/s", "{:.3f}", group=g)
        rep.add(f"jet{k}_Ug", pre + "çapraz akış hızı U_g", Ug, "m/s", "{:.2f}", group=g)
        rep.add(f"jet{k}_J", pre + "momentum akı oranı J", J, "", "{:.1f}",
                note="Holdeman deneyleri J ≈ 10–100", group=g)
        rep.add(f"jet{k}_Y", pre + "penetrasyon Y_max", Ymax, "mm", "{:.1f}", note="Norster/Lefebvre",
                group=g)
        rep.add(f"jet{k}_YH", pre + "Y_max / (delik–eksen mesafesi)", Ymax / H_pen, "", "{:.2f}",
                note=">1: jet eksene ulaşır, karşılıklı jetler çarpışır", group=g)
        if square:
            m = max(row.n // 4, 1)
            S = 2.0 * H / m
            C = (S / (2.0 * H)) * math.sqrt(J)
            C_opt = C_OPT_OPPOSED
            n_opt = 4.0 * math.sqrt(J) / C_opt
            note = "karşılıklı hizalı sıralar, optimum ≈ 1.25"
        else:
            C = math.pi * math.sqrt(2.0 * J) / row.n
            C_opt = C_OPT_CAN
            n_opt = math.pi * math.sqrt(2.0 * J) / C_opt
            note = "silindirik kanal, optimum ≈ 2.5"
        rep.add(f"jet{k}_C", pre + "Holdeman C", C, "", "{:.2f}", note=note, group=g)
        rep.add(f"jet{k}_nopt", pre + "optimum delik sayısı", n_opt, "", "{:.1f}", group=g)
        if math.isfinite(C):
            if C > 2 * C_opt:
                rep.warn(f"{k}. sıra: Holdeman C = {C:.2f} > 2×optimum ({2 * C_opt:.2f}) — aşırı penetrasyon; "
                         f"jetler karşı duvara/merkeze çarpar. Delik sayısını ~{n_opt:.0f}'e çıkarın veya "
                         "çapı küçültün.")
            elif C < 0.5 * C_opt:
                rep.warn(f"{k}. sıra: Holdeman C = {C:.2f} < optimum/2 ({0.5 * C_opt:.2f}) — yetersiz "
                         "penetrasyon; jetler duvar yakınında kalır. Delik sayısını azaltın.")
        flows.append((row, mj))
        m_up += mj
    m_tot = m_up
    rep.add("m_tot_all", "Toplam hava (swirler + jetler)", m_tot * 1e3, "g/s", "{:.3f}", group=g)
    rep.add("split_sw", "Hava dağılımı: swirler / toplam", 100 * m_swirl / m_tot, "%", "{:.1f}", group=g)
    for row, mj in flows:
        rep.add(f"split_j{row.k}", f"Hava dağılımı: {row.k}. sıra / toplam", 100 * mj / m_tot, "%", "{:.1f}",
                note="mini turbojet örneği: primer 20 / ikincil 30 / seyreltme 50 %", group=g)
    last = rows[-1]
    L_after = p.cfd_chamber_l - last.x_rel
    rep.add("L_dz", "Son sıradan çıkışa mesafe / D_L", L_after / D_L, "", "{:.2f}",
            note="seyreltme bölgesi tipik 1.5–2·D_L", group=g)
    if len(rows) > 1 and L_after / D_L < 1.5:
        rep.info(f"Son delik sırasından çıkışa {L_after / D_L:.2f}·D_L — tipik seyreltme bölgesi "
                 "uzunluğu 1.5–2·D_L (ISABE ders notu); çıkış sıcaklık profili için odayı uzatabilirsiniz.")
    if 100 * (m_tot - m_swirl) / m_tot > 80:
        rep.warn("Jet delikleri toplam havanın %80'inden fazlasını alıyor — swirler hava payı çok düşük.")
