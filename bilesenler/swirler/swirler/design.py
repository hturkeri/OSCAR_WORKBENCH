"""
Radial-radial swirler tasarım hesapları ve meridyen (x–r) profil üretimi.

Bu modül OpenCASCADE'e bağımlı DEĞİLDİR; hem CAD çekirdeği (geometry.py) hem de GUI'deki
2B kesit çizimi aynı profil tanımını kullanır. Böylece çizim ile katı model birebir tutarlıdır.

Kullanılan bağıntılar
---------------------
1) Kademe boğaz alanı
      düz / kavisli kanat : A = N · b · (p·cos α − t),     p = 2π R_i / N
      dikdörtgen kanal     : A = N · b · w
      dairesel delik       : A = N · π d² / 4
2) Kademe debisi (sıkıştırılamaz, ΔP/P küçük):  ṁ = C_d · A · sqrt(2 ρ ΔP)
   Karşılaştırma: Lefebvre & Ballal swirler bağıntısı
      ṁ = sqrt( 2 ρ ΔP / ( K_sw (sec α / A_sw)² − 1/A_L² ) ),  K_sw = 1.30 düz, 1.15 eğri kanat
   (A_sw·cos α = boğaz alanı alınarak radyal kademeye uyarlanmıştır.)
3) Geometrik swirl sayısı (açısal momentum korunumu + düzgün eksenel hız varsayımı)
      G_θ = ρ Q² · e / A_boğaz ,  e = R_i sin α (kanal ekseninin eksenden uzaklığı)
      G_x = ρ Q² / A_e
      S   = G_θ / (G_x R_e) = A_e · R_i · sin α / (A_boğaz · R_e)
   Düz kanat için bu ifade, Beér–Chigier blokajlı formuyla özdeştir:
      S = A_e tan α / (2π b R_e (1 − ψ)),  ψ = N t / (2π R_i cos α)   (Sheen vd. 1996 blokaj tanımı)
4) Toplam swirl sayısı
      kütle ağırlıklı (Halpin; Kıyıcı 2022):  S_top = Σ |S_i| ṁ_i / ṁ
      net açısal momentum (işaretli):          S_net = Σ s_i G_θ,i / (G_x,top R_c)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from .params import Params

R_AIR = 287.05
DEG = math.pi / 180.0


# --------------------------------------------------------------------------------------
# Profil segmentleri
# --------------------------------------------------------------------------------------
@dataclass
class Seg:
    kind: str  # 'line' | 'ellipse' | 'arc'
    p0: Tuple[float, float]
    p1: Tuple[float, float]
    tag: str = ""
    center: Optional[Tuple[float, float]] = None
    ax: float = 0.0  # elips: x yarı-ekseni | yay: yarıçap
    ar: float = 0.0  # elips: r yarı-ekseni

    def length(self) -> float:
        return math.hypot(self.p1[0] - self.p0[0], self.p1[1] - self.p0[1])

    def sample(self, n: int = 24) -> np.ndarray:
        if self.kind == "line":
            return np.array([self.p0, self.p1], dtype=float)
        cx, cr = self.center
        if self.kind == "arc":
            # dairesel yay: p0 → p1, kısa yoldan (|Δφ| < π)
            a0 = math.atan2(self.p0[1] - cr, self.p0[0] - cx)
            a1 = math.atan2(self.p1[1] - cr, self.p1[0] - cx)
            da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
            phi = a0 + np.linspace(0.0, da, n)
            pts = np.column_stack([cx + self.ax * np.cos(phi), cr + self.ax * np.sin(phi)])
            pts[0], pts[-1] = self.p0, self.p1
            return pts
        # çeyrek elips: φ = π → 3π/2  (bkz. venturi çan ağzı)
        phi = np.linspace(math.pi, 1.5 * math.pi, n)
        return np.column_stack([cx + self.ax * np.cos(phi), cr + self.ar * np.sin(phi)])


def _add(segs: List[Seg], seg: Seg, tol: float = 1e-7) -> None:
    if seg.length() > tol:
        segs.append(seg)


def polyline(segs: List[Seg], n: int = 24) -> np.ndarray:
    pts = []
    for s in segs:
        sp = s.sample(n)
        if pts:
            sp = sp[1:]
        pts.extend(sp.tolist())
    return np.array(pts)


# --------------------------------------------------------------------------------------
# İstasyonlar ve türetilmiş ölçüler
# --------------------------------------------------------------------------------------
@dataclass
class Stations:
    x_front: float
    x_p0: float
    x_p1: float
    x_s0: float
    x_s1: float
    x_aft: float
    x_f0: float
    x_fe: float
    x_t0: float
    x_t1: float
    x_ve: float
    r_ve: float
    r_vo: float
    r_lip: float
    r_fe: float
    r_fe_out: float
    r_fp: float
    r_sp: float
    r_ap: float
    r_co: float
    x_in: float = 0.0
    x_out: float = 0.0
    r_env_max: float = 0.0
    r_exit: float = 0.0  # swirl cup çıkış düzlemindeki akış yarıçapı (x = x_fe)
    r_inlet_p: float = 0.0  # primer kademe giriş yarıçapı (kanat dış R veya kanatsız boşluk dış R)
    r_inlet_s: float = 0.0
    # kap–flare geçiş yuvarlatması (R_f = 0 ise fil_r = 0)
    fil_r: float = 0.0
    fil_d: float = 0.0  # teğet uzunluğu R_f·tan(dönüş/2)
    fil_turn: float = 0.0  # dönüş açısı [rad] (flare: θ_f, flaresiz: 90°)
    fil_p0: Tuple[float, float] = (0.0, 0.0)  # kap silindiri üzerindeki teğet noktası
    fil_p1: Tuple[float, float] = (0.0, 0.0)  # flare konisi / çıkış düzlemi üzerindeki teğet noktası
    fil_c: Tuple[float, float] = (0.0, 0.0)  # yay merkezi


def injector(p: Params) -> Tuple[float, bool]:
    """(etkin ferrule yarıçapı, nozul var mı) — enjektör yuvası seçeneğine göre."""
    mode = p.get("inj_mode", "open")
    if mode == "closed":
        return 0.0, False
    noz = bool(p.noz_include) and p.noz_r > 0
    if mode == "tight":
        return (float(p.noz_r) if noz else max(float(p.ferrule_r), 0.0)), noz
    return max(float(p.ferrule_r), 0.0), noz


def inlet_radii(p: Params) -> Tuple[float, float, float, float]:
    """(primer kanat dış R, primer giriş R, sekonder kanat dış R, sekonder giriş R).

    'Eşit yükseklik' açıkken her iki kademenin girişi R = max(R_o,p, R_o,s) olur. Uzatma modunda
    kısa kademenin kanat dış yarıçapı da bu değere çıkar; kanatsız modda kanat halkası aynı kalır ve
    aradaki halka kanatsız radyal giriş boşluğudur.
    """
    rp, rs = float(p.prim_r_out), float(p.sec_r_out)
    if not p.get("inlet_equal", False):
        return rp, rp, rs, rs
    R = max(rp, rs)
    if p.get("inlet_equal_mode", "extend") == "extend":
        return R, R, R, R
    return rp, R, rs, R


def stations(p: Params) -> Stations:
    x_p0 = 0.0
    x_front = x_p0 - p.front_t
    x_p1 = x_p0 + p.prim_b
    x_s0 = x_p1 + p.sep_t
    x_s1 = x_s0 + p.sec_b
    x_aft = x_s1 + p.aft_t
    x_f0 = x_s1 + max(p.cup_l, 0.0)
    x_fe = x_f0 + max(p.flare_l, 0.0)
    x_t0 = x_p1 + p.ven_l_conv
    x_t1 = x_t0 + p.ven_l_throat
    x_ve = x_t1 + p.ven_l_div
    r_ve = p.ven_r_throat + p.ven_l_div * math.tan(p.ven_div_angle * DEG)
    r_vo = max(p.ven_r_in, r_ve) + p.ven_wall_t
    r_lip = min(r_ve + p.ven_lip_t, r_vo) if p.ven_lip_taper > 0 else r_vo
    th = p.flare_angle * DEG
    if p.flare_l > 0:
        r_fe = p.cup_r + p.flare_l * math.tan(th)
        r_fe_out = r_fe + p.flare_t / math.cos(th)
    else:
        r_fe = p.cup_r
        r_fe_out = p.cup_r + p.cup_t
    _, rin_p, _, rin_s = inlet_radii(p)
    r_fp = rin_p + p.rim
    r_sp = max(rin_p, rin_s) + p.rim
    r_ap = rin_s + p.rim
    r_co = p.cup_r + p.cup_t
    st = Stations(x_front, x_p0, x_p1, x_s0, x_s1, x_aft, x_f0, x_fe, x_t0, x_t1, x_ve, r_ve, r_vo,
                  r_lip, r_fe, r_fe_out, r_fp, r_sp, r_ap, r_co)
    st.r_env_max = max(r_fp, r_sp, r_ap, r_co, r_fe_out)
    st.x_in = x_front - p.cfd_plenum_l
    st.x_out = x_fe + p.cfd_chamber_l
    st.r_exit = r_fe
    st.r_inlet_p, st.r_inlet_s = rin_p, rin_s
    # --- kap–flare geçiş yuvarlatması --------------------------------------------
    R = max(float(p.get("flare_fillet_r", 0.0)), 0.0)
    if R > 1e-6:
        turn = th if p.flare_l > 0 else 0.5 * math.pi
        d = R * math.tan(0.5 * turn)
        st.fil_r, st.fil_d, st.fil_turn = R, d, turn
        st.fil_p0 = (x_f0 - d, p.cup_r)
        st.fil_c = (x_f0 - d, p.cup_r + R)
        if p.flare_l > 0:
            st.fil_p1 = (x_f0 + d * math.cos(th), p.cup_r + d * math.sin(th))
        else:  # flaresiz: çıkış dudağı 90° köşesi, teğet noktası çıkış düzleminde
            st.fil_p1 = (x_f0, p.cup_r + R)
            st.r_exit = p.cup_r + R
    return st


def fillet_segment(st: Stations) -> Optional[Seg]:
    if st.fil_r <= 0:
        return None
    return Seg("arc", st.fil_p0, st.fil_p1, "kap_flare_yuvarlatma", center=st.fil_c, ax=st.fil_r)


# --------------------------------------------------------------------------------------
# Meridyen profiller
# --------------------------------------------------------------------------------------
def fluid_profile(p: Params, st: Optional[Stations] = None) -> List[Seg]:
    """Swirl cup iç akış hacminin (kanat halkaları hariç) kapalı meridyen profili."""
    st = st or stations(p)
    s: List[Seg] = []
    Rpi, Rvin, Rt = p.prim_r_in, p.ven_r_in, p.ven_r_throat
    _add(s, Seg("line", (st.x_p0, 0.0), (st.x_p0, Rpi), "on_duvar"))
    _add(s, Seg("line", (st.x_p0, Rpi), (st.x_p1, Rpi), "primer_halka"))
    _add(s, Seg("line", (st.x_p1, Rpi), (st.x_p1, Rvin), "ayirici_on"))
    # konverjan
    if p.ven_l_conv > 1e-6 and Rvin - Rt > 1e-6:
        if p.ven_inlet_shape == "ellipse":
            _add(s, Seg("ellipse", (st.x_p1, Rvin), (st.x_t0, Rt), "venturi_konverjan",
                        center=(st.x_t0, Rvin), ax=p.ven_l_conv, ar=Rvin - Rt))
        else:
            _add(s, Seg("line", (st.x_p1, Rvin), (st.x_t0, Rt), "venturi_konverjan"))
    else:
        _add(s, Seg("line", (st.x_p1, Rvin), (st.x_t0, Rt), "venturi_konverjan"))
    _add(s, Seg("line", (st.x_t0, Rt), (st.x_t1, Rt), "venturi_bogaz"))
    _add(s, Seg("line", (st.x_t1, Rt), (st.x_ve, st.r_ve), "venturi_diverjan"))
    _add(s, Seg("line", (st.x_ve, st.r_ve), (st.x_ve, st.r_lip), "venturi_dudak"))
    x_tap = st.x_ve - (p.ven_lip_taper if st.r_lip < st.r_vo else 0.0)
    _add(s, Seg("line", (st.x_ve, st.r_lip), (x_tap, st.r_vo), "venturi_dudak_pah"))
    _add(s, Seg("line", (x_tap, st.r_vo), (st.x_s0, st.r_vo), "venturi_dis"))
    _add(s, Seg("line", (st.x_s0, st.r_vo), (st.x_s0, p.sec_r_in), "ayirici_arka"))
    _add(s, Seg("line", (st.x_s0, p.sec_r_in), (st.x_s1, p.sec_r_in), "sekonder_halka"))
    _add(s, Seg("line", (st.x_s1, p.sec_r_in), (st.x_s1, p.cup_r), "arka_plaka"))
    fil = fillet_segment(st)
    if fil is None:
        _add(s, Seg("line", (st.x_s1, p.cup_r), (st.x_f0, p.cup_r), "kap"))
        _add(s, Seg("line", (st.x_f0, p.cup_r), (st.x_fe, st.r_fe), "flare"))
    else:
        _add(s, Seg("line", (st.x_s1, p.cup_r), st.fil_p0, "kap"))
        s.append(fil)
        if p.flare_l > 0:
            _add(s, Seg("line", st.fil_p1, (st.x_fe, st.r_fe), "flare"))
    _add(s, Seg("line", (st.x_fe, st.r_exit), (st.x_fe, 0.0), "cikis"))
    _add(s, Seg("line", (st.x_fe, 0.0), (st.x_p0, 0.0), "eksen"))
    return s


def envelope_profile(p: Params, st: Optional[Stations] = None, closed_bore: bool = False) -> List[Seg]:
    """Donanımın dış zarfı (iç akış hacmi dahil 'dolu' bölge). Donanım = zarf − akış hacmi."""
    st = st or stations(p)
    pts = envelope_points(p, st, closed_bore)
    segs: List[Seg] = []
    for a, b in zip(pts, pts[1:] + pts[:1]):
        _add(segs, Seg("line", a, b))
    return segs


def envelope_points(p: Params, st: Stations, closed_bore: bool = False) -> List[Tuple[float, float]]:
    rf = 0.0 if closed_bore else injector(p)[0]
    pts: List[Tuple[float, float]] = [
        (st.x_front, rf), (st.x_front, st.r_fp), (st.x_p0, st.r_fp), (st.x_p0, st.r_inlet_p),
        (st.x_p1, st.r_inlet_p), (st.x_p1, st.r_sp), (st.x_s0, st.r_sp), (st.x_s0, st.r_inlet_s),
        (st.x_s1, st.r_inlet_s), (st.x_s1, st.r_ap), (st.x_aft, st.r_ap),
    ]
    th = p.flare_angle * DEG
    if p.flare_l > 0:
        t_cos = p.flare_t / math.cos(th)
        x_int = st.x_f0 + (st.r_co - p.cup_r - t_cos) / math.tan(th)
        if x_int >= st.x_fe:
            pts += [(st.x_aft, st.r_co), (st.x_fe, st.r_co)]
        elif x_int >= st.x_aft:
            pts += [(st.x_aft, st.r_co), (x_int, st.r_co), (st.x_fe, st.r_fe_out)]
        else:
            r_a = p.cup_r + t_cos + (st.x_aft - st.x_f0) * math.tan(th)
            pts += [(st.x_aft, r_a), (st.x_fe, st.r_fe_out)]
    else:
        pts += [(st.x_aft, st.r_co), (st.x_fe, st.r_co)]
    pts += [(st.x_fe, 0.0), (st.x_p0, 0.0)]
    if rf > 0:
        pts += [(st.x_p0, rf)]
    else:
        pts += [(st.x_front, 0.0)]
    return pts


# --------------------------------------------------------------------------------------
# Köşe yuvarlatmaları (meridyen kesitte analitik; 3B'de eksen etrafında döndürülür)
# --------------------------------------------------------------------------------------
@dataclass
class CornerFillet:
    """Kesitteki bir köşenin yuvarlatması.

    e1, e2: köşeden çıkan iki sınır doğrultusu (birim). Yuvarlatma bölgesi (spandrel) V–p0 doğrusu,
    p0→p1 yayı ve p1–V doğrusu ile sınırlıdır. target:
      fluid_add    : köşe malzemesi kaldırılır, iç akış hacmine eklenir (dışbükey donanım köşesi, akış tarafı)
      fluid_remove : akış hacminden çıkarılır, donanıma eklenir (içbükey donanım köşesi, akış tarafı)
      env_remove   : zarftan çıkarılır (dış/plenum tarafı dışbükey köşe)
      env_add      : zarfa eklenir (dış/plenum tarafı içbükey köşe)
    """
    key: str
    group: str
    desc: str
    V: Tuple[float, float]
    e1: Tuple[float, float]
    e2: Tuple[float, float]
    target: str
    R_req: float
    R: float = 0.0
    d: float = 0.0
    p0: Tuple[float, float] = (0.0, 0.0)
    p1: Tuple[float, float] = (0.0, 0.0)
    c: Tuple[float, float] = (0.0, 0.0)
    clamped: bool = False

    def segments(self) -> List[Seg]:
        return [Seg("line", self.V, self.p0), Seg("arc", self.p0, self.p1, "yuvarlatma", center=self.c, ax=self.R),
                Seg("line", self.p1, self.V)]

    def polygon(self, n: int = 16) -> np.ndarray:
        arc = Seg("arc", self.p0, self.p1, center=self.c, ax=self.R).sample(n)
        return np.vstack([[self.V], arc])


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def _make_fillet(key, group, desc, V, e1, e2, target, R_req, L1, L2, f1=0.45, f2=0.45) -> Optional[CornerFillet]:
    if R_req <= 0:
        return None
    e1, e2 = _unit(e1), _unit(e2)
    phi = math.acos(float(np.clip(e1 @ e2, -1.0, 1.0)))  # köşe iç açısı (iki sınır arası)
    if phi < 1e-3 or phi > math.pi - 0.26:  # ~165°'den düz köşeler yuvarlatılmaz
        return None
    t = math.tan(0.5 * phi)
    d = R_req / t
    dmax = min(f1 * L1, f2 * L2)
    clamped = False
    if d > dmax:
        d = max(dmax, 0.0)
        clamped = True
    R = d * t
    if R < 1e-3:
        return None
    V = np.asarray(V, dtype=float)
    bis = _unit(e1 + e2)
    c = V + bis * (R / math.sin(0.5 * phi))
    p0, p1 = V + d * e1, V + d * e2
    return CornerFillet(key, group, desc, tuple(V), tuple(e1), tuple(e2), target, R_req, R, d, tuple(p0),
                        tuple(p1), tuple(c), clamped)


def corner_fillets(p: Params, st: Optional[Stations] = None) -> List[CornerFillet]:
    """Kullanıcı yarıçaplarına (fil_A..fil_D) göre tüm köşe yuvarlatmalarını üretir."""
    st = st or stations(p)
    RA, RB, RC, RD = (float(p.get(k, 0.0)) for k in ("fil_A", "fil_B", "fil_C", "fil_D"))
    out: List[CornerFillet] = []
    tol = 1e-9

    def add(f):
        if f is not None:
            out.append(f)

    rf_eff = injector(p)[0]
    # ---- A: kanal giriş kenarları (kanal ortasından kesitte plaka uçları) ----------------
    flushA = lambda r, rin: abs(r - rin) < 1e-6
    sp_, ss_ = stage(p, "primary", st), stage(p, "secondary", st)
    # kanal ağzı plakalara değiyor mu? (düz/kavisli kanat ve dikdörtgen kanal: evet; delik: hayır,
    # kanatsız giriş boşluğu varsa evet)
    touches = {k: (sg.vtype != "hole" or sg.r_inlet > sg.r_out + 1e-9) for k, sg in (("p", sp_), ("s", ss_))}
    for key, desc, V, e1, rin, t_pl, L2, stg in (
            ("A1", "ön plaka — primer giriş kenarı", (st.x_p0, st.r_fp), (-1, 0), st.r_inlet_p, p.front_t,
             st.r_fp - p.prim_r_in, "p"),
            ("A2", "ayırıcı plaka — primer giriş kenarı", (st.x_p1, st.r_sp), (1, 0), st.r_inlet_p, p.sep_t,
             st.r_sp - p.prim_r_in, "p"),
            ("A3", "ayırıcı plaka — sekonder giriş kenarı", (st.x_s0, st.r_sp), (-1, 0), st.r_inlet_s, p.sep_t,
             st.r_sp - p.sec_r_in, "s"),
            ("A4", "arka plaka — sekonder giriş kenarı", (st.x_s1, st.r_ap), (1, 0), st.r_inlet_s, p.aft_t,
             st.r_ap - p.cup_r, "s")):
        internal = flushA(V[1], rin)
        if internal and not touches[stg]:
            continue  # delikli halka plakayla aynı silindirde: ağız kenarları 3B delik kenarıdır
        L2_eff = L2 if internal else max(V[1] - rin, 0.0)
        add(_make_fillet(key, "A", desc, V, e1, (0, -1), "fluid_add" if internal else "env_remove", RA,
                         t_pl, L2_eff, 0.45, 0.45 if internal else 0.95))
    # ---- A (devam): ön/arka plakanın dış kenarları — hava giriş silindiri üzerinde ---------
    add(_make_fillet("A5", "A", "ön plaka — ön dış kenar", (st.x_front, st.r_fp), (1, 0), (0, -1), "env_remove", RA,
                     p.front_t, st.r_fp - rf_eff, 0.45, 0.9))
    env = envelope_points(p, st)
    area = 0.0
    for (x0, y0), (x1, y1) in zip(env, env[1:] + env[:1]):
        area += x0 * y1 - x1 * y0
    orient = 1.0 if area > 0 else -1.0
    i_aft = next(i for i, q in enumerate(env) if abs(q[0] - st.x_aft) < tol and abs(q[1] - st.r_ap) < tol)
    i_axis = next(i for i, q in enumerate(env) if abs(q[0] - st.x_fe) < tol and abs(q[1]) < tol)
    below = env[i_aft + 1]
    add(_make_fillet("A6", "A", "arka plaka — arka dış kenar", (st.x_aft, st.r_ap), (-1, 0),
                     _unit(np.subtract(below, (st.x_aft, st.r_ap))), "env_remove", RA, p.aft_t,
                     math.dist(below, (st.x_aft, st.r_ap)), 0.45, 0.45))
    # ---- C: kap / flare dış köşeleri -----------------------------------------------------
    k = 1
    for i in range(i_aft + 1, i_axis):
        V, P, N = np.array(env[i]), np.array(env[i - 1]), np.array(env[i + 1])
        last = i == i_axis - 1
        if last:  # flare/kap dış ucu: gerçek kenar çıkış düzleminde r_exit'e kadar iner
            N = np.array([st.x_fe, st.r_exit])
        a, b = V - P, N - V
        cross = a[0] * b[1] - a[1] * b[0]
        convex = cross * orient > 0
        add(_make_fillet(f"C{k}", "C", "flare/kap dış ucu" if last else "kap/flare dış köşesi", tuple(V), P - V,
                         N - V, "env_remove" if convex else "env_add", RC, float(np.linalg.norm(a)),
                         float(np.linalg.norm(b)), 0.45, 0.45))
        k += 1
    # ---- B, D: akış profili köşeleri -----------------------------------------------------
    segs = fluid_profile(p, st)
    poly = polyline(segs, n=64)
    farea = float(np.sum(poly[:-1, 0] * poly[1:, 1] - poly[1:, 0] * poly[:-1, 1]))
    forient = 1.0 if farea > 0 else -1.0
    skip_tags = {"primer_halka", "sekonder_halka", "eksen", "on_duvar"}
    r_skip = {("kap", "flare"), ("kap", "cikis"), ("kap", "kap_flare_yuvarlatma"),
              ("kap_flare_yuvarlatma", "flare"), ("kap_flare_yuvarlatma", "cikis")}
    D_tags = {"venturi_dudak", "venturi_dudak_pah"}
    names = {("venturi_bogaz", "venturi_diverjan"): "venturi boğaz → diverjan",
             ("venturi_konverjan", "venturi_diverjan"): "venturi boğaz → diverjan",
             ("ayirici_on", "venturi_konverjan"): "ayırıcı plaka → venturi girişi",
             ("venturi_konverjan", "venturi_bogaz"): "venturi konverjan → boğaz",
             ("venturi_dis", "ayirici_arka"): "ayırıcı plaka – venturi dış duvarı",
             ("arka_plaka", "kap"): "arka plaka iç dudağı (sekonder dönüşü)",
             ("flare", "cikis"): "flare çıkışı iç kenarı"}
    nb = nd = 1
    for sa, sb in zip(segs, segs[1:]):
        pair = (sa.tag, sb.tag)
        if sa.tag in skip_tags or sb.tag in skip_tags or pair in r_skip:
            continue
        V = np.array(sa.p1, dtype=float)
        ta = sa.sample(200)
        tb = sb.sample(200)
        e1 = _unit(ta[-2] - V) if len(ta) > 2 else _unit(np.array(sa.p0) - V)
        e2 = _unit(tb[1] - V) if len(tb) > 2 else _unit(np.array(sb.p1) - V)
        L1, L2 = sa.length(), sb.length()
        if pair == ("flare", "cikis"):  # dudak uç yüzü yukarı çıkar
            e2 = np.array([0.0, 1.0])
            L2 = st.r_fe_out - st.r_exit
        a, b = -e1, e2
        cross = a[0] * b[1] - a[1] * b[0]
        fluid_convex = cross * forient > 0
        target = "fluid_remove" if fluid_convex else "fluid_add"
        if pair == ("flare", "cikis"):
            target = "fluid_add"
        if sa.tag in D_tags or sb.tag in D_tags or pair == ("venturi_diverjan", "venturi_dudak"):
            add(_make_fillet("D", "D", "venturi dudağı", tuple(V), e1, e2, target, RD, L1, L2))
        else:
            add(_make_fillet("B", "B", names.get(pair, f"{sa.tag} → {sb.tag}"), tuple(V), e1, e2, target, RB,
                             L1, L2))
    # grup içinde eksenel sıraya göre yeniden numarala
    for g in "ABCD":
        for i, f in enumerate(sorted((f for f in out if f.group == g), key=lambda f: (f.V[0], -f.V[1])), 1):
            f.key = f"{g}{i}"
    return out


# --------------------------------------------------------------------------------------
# Kanat / kanal kesitleri (r–θ düzlemi, açısal konum 0)
# --------------------------------------------------------------------------------------
@dataclass
class StageGeom:
    name: str
    vtype: str
    n: int
    alpha: float  # rad
    beta_in: float  # rad
    r_in: float
    r_out: float
    b: float
    t: float
    w: float
    d: float
    sign: int
    x0: float
    x1: float
    cd: float
    r_inlet: float = 0.0  # kademe giriş yarıçapı (> r_out ise arada kanatsız boşluk)

    @property
    def pitch(self) -> float:
        return 2 * math.pi * self.r_in / self.n

    @property
    def offset(self) -> float:
        """Kanal ekseninin eksene en yakın uzaklığı e = R_i sin α (moment kolu)."""
        return self.r_in * math.sin(self.alpha)

    def lam_out(self) -> float:
        """Düz kanat hattı üzerinde R_i'den R_o'ya uzaklık."""
        e = self.offset
        return -self.r_in * math.cos(self.alpha) + math.sqrt(max(self.r_out ** 2 - e ** 2, 0.0))

    def flow_dir(self) -> np.ndarray:
        """Çıkışta akış yönü (θ=0 konumunda, (y,z) düzleminde)."""
        return np.array([-math.cos(self.alpha), self.sign * math.sin(self.alpha)])

    def line_point(self, lam: float) -> np.ndarray:
        """Kanal/kanat orta hattında, çıkış noktasından memba yönünde λ uzaklıktaki nokta."""
        return np.array([self.r_in, 0.0]) - lam * self.flow_dir()

    def throat_width(self) -> float:
        if self.vtype in ("flat", "curved"):
            return self.pitch * math.cos(self.alpha) - self.t
        if self.vtype == "slot":
            return self.w
        return self.d

    def throat_area(self) -> float:
        if self.vtype in ("flat", "curved"):
            return self.n * self.b * self.throat_width()
        if self.vtype == "slot":
            return self.n * self.b * self.w
        return self.n * math.pi * self.d ** 2 / 4.0

    def blockage(self) -> float:
        if self.vtype in ("flat", "curved"):
            return self.n * self.t / (2 * math.pi * self.r_in * max(math.cos(self.alpha), 1e-9))
        return float("nan")

    def ksw(self) -> float:
        return 1.15 if self.vtype == "curved" else 1.30

    # ---- kesit noktaları -----------------------------------------------------------
    def camber(self, n: int = 41, ext_in: float = 0.0, ext_out: float = 0.0) -> np.ndarray:
        """Kanat orta hattı (y, z) noktaları; dış uç → iç uç sırasıyla."""
        if self.vtype != "curved":
            l_o = self.lam_out()
            lam = np.linspace(l_o + ext_out, -ext_in, n)
            return np.array([self.line_point(L) for L in lam])
        ri, ro = self.r_in, self.r_out
        r = np.linspace(ro, ri, n)
        beta = self.alpha + (self.beta_in - self.alpha) * (r - ri) / max(ro - ri, 1e-9)
        # θ(r) = −s ∫_{R_i}^{r} tanβ/ρ dρ  (trapez, R_i'den dışa doğru)
        rr = r[::-1]
        bb = beta[::-1]
        f = np.tan(bb) / rr
        integ = np.concatenate([[0.0], np.cumsum(0.5 * (f[1:] + f[:-1]) * np.diff(rr))])
        theta = (-self.sign * integ)[::-1]
        pts = np.column_stack([r * np.cos(theta), r * np.sin(theta)])
        # teğet uzatmalar
        if ext_out > 0:
            t0 = pts[0] - pts[1]
            t0 /= np.linalg.norm(t0)
            pts = np.vstack([pts[0] + ext_out * t0, pts])
        if ext_in > 0:
            t1 = pts[-1] - pts[-2]
            t1 /= np.linalg.norm(t1)
            pts = np.vstack([pts, pts[-1] + ext_in * t1])
        return pts

    def section_outline(self, ext_in: float, ext_out: float, n: int = 41,
                        thickness: Optional[float] = None) -> Tuple[np.ndarray, np.ndarray]:
        """Kanat (veya kanal) kesitinin iki yan çizgisi: (side_a, side_b), aynı yönde (dış→iç)."""
        th = self.t if thickness is None else thickness
        c = self.camber(n, ext_in, ext_out)
        tang = np.gradient(c, axis=0)
        tang /= np.linalg.norm(tang, axis=1)[:, None]
        nrm = np.column_stack([-tang[:, 1], tang[:, 0]])
        return c + 0.5 * th * nrm, c - 0.5 * th * nrm

    def angular_span(self) -> float:
        """Kanadın R_o ile R_i arasındaki açısal kapsamı (rad)."""
        c = self.camber(81)
        ang = np.unwrap(np.arctan2(c[:, 1], c[:, 0]))
        return float(abs(ang[-1] - ang[0]))


def stage(p: Params, which: str, st: Optional[Stations] = None) -> StageGeom:
    st = st or stations(p)
    pre = "prim" if which == "primary" else "sec"
    x0, x1 = (st.x_p0, st.x_p1) if which == "primary" else (st.x_s0, st.x_s1)
    ro_p, ri_p, ro_s, ri_s = inlet_radii(p)
    r_out, r_inlet = (ro_p, ri_p) if which == "primary" else (ro_s, ri_s)
    return StageGeom(
        name=which, vtype=p[f"{pre}_type"], n=int(p[f"{pre}_n"]), alpha=p[f"{pre}_angle"] * DEG,
        beta_in=p[f"{pre}_inlet_angle"] * DEG, r_in=p[f"{pre}_r_in"], r_out=r_out,
        b=p[f"{pre}_b"], t=p[f"{pre}_t"], w=p[f"{pre}_w"], d=p[f"{pre}_d"], sign=int(p[f"{pre}_dir"]),
        x0=x0, x1=x1, cd=p[f"{pre}_cd"], r_inlet=r_inlet,
    )


# --------------------------------------------------------------------------------------
# Hesaplar
# --------------------------------------------------------------------------------------
@dataclass
class Result:
    label: str
    value: float
    unit: str = ""
    fmt: str = "{:.3f}"
    note: str = ""
    group: str = ""
    key: str = ""  # DesignReport.values anahtarı

    def text(self) -> str:
        if isinstance(self.value, str):
            return self.value
        if self.value is None or (isinstance(self.value, float) and not math.isfinite(self.value)):
            return "—"
        return self.fmt.format(self.value)


@dataclass
class Requirement:
    """Bir isterin değerlendirmesi. kind: 'max' (değer ≤ sınır), 'min' (değer ≥ sınır), 'range' (lo ≤ değer ≤ hi).

    margin, değerin birimindedir ve sağlanıyorsa ≥ 0'dır: max → sınır − değer, min → değer − sınır,
    range → min(değer − lo, hi − değer). enabled = False ise ister değerlendirilmez (ok = True), değer ve
    pay yine hesaplanır. value_key / margin_key: DesignReport.values içindeki karşılık gelen anahtarlar.
    """
    key: str
    label: str
    unit: str
    kind: str
    value: float
    limit: object  # float | (lo, hi)
    enabled: bool = True
    ok: bool = True
    margin: float = float("nan")
    value_key: str = ""
    margin_key: str = ""
    note: str = ""
    fmt: str = "{:.3f}"

    def limit_text(self) -> str:
        if self.kind == "range":
            lo, hi = self.limit
            return f"{self.fmt.format(lo)} – {self.fmt.format(hi)}"
        return ("≤ " if self.kind == "max" else "≥ ") + self.fmt.format(self.limit)

    def value_text(self) -> str:
        return self.fmt.format(self.value) if math.isfinite(self.value) else "—"

    def margin_text(self) -> str:
        return (("+" if self.margin >= 0 else "") + self.fmt.format(self.margin)) if math.isfinite(self.margin) \
            else "—"


@dataclass
class DesignReport:
    results: List[Result] = field(default_factory=list)
    issues: List[Tuple[str, str]] = field(default_factory=list)  # (seviye, mesaj)
    values: Dict[str, float] = field(default_factory=dict)
    requirements: List[Requirement] = field(default_factory=list)

    @property
    def requirements_ok(self) -> bool:
        return all(r.ok for r in self.requirements)

    def requirement(self, key: str) -> Optional[Requirement]:
        return next((r for r in self.requirements if r.key == key), None)

    @property
    def has_errors(self) -> bool:
        return any(lv == "error" for lv, _ in self.issues)

    def add(self, key: str, label: str, value, unit: str = "", fmt: str = "{:.3f}", note: str = "",
            group: str = "") -> None:
        self.values[key] = value
        self.results.append(Result(label, value, unit, fmt, note, group, key))

    def err(self, msg: str) -> None:
        self.issues.append(("error", msg))

    def warn(self, msg: str) -> None:
        self.issues.append(("warn", msg))

    def info(self, msg: str) -> None:
        self.issues.append(("info", msg))

    def as_text(self) -> str:
        lines = []
        grp = None
        for r in self.results:
            if r.group != grp:
                grp = r.group
                lines.append(f"\n[{grp}]")
            lines.append(f"  {r.label:<46s} {r.text():>12s} {r.unit}")
        if self.requirements:
            lines.append("\n[İsterler]")
            for q in self.requirements:
                st = ("✓" if q.ok else "✗") if q.enabled else "–"
                lines.append(f"  {st} {q.label:<44s} {q.value_text():>10s} {q.unit:<5s} sınır {q.limit_text()}"
                             f"  pay {q.margin_text()}" + ("" if q.enabled else "  (devre dışı)"))
        if self.issues:
            lines.append("\n[Kontroller]")
            for lv, m in self.issues:
                lines.append(f"  ({lv}) {m}")
        return "\n".join(lines)


def sutherland_mu(T: float) -> float:
    return 1.716e-5 * (T / 273.15) ** 1.5 * (273.15 + 110.4) / (T + 110.4)


def check_geometry(p: Params, st: Stations, rep: DesignReport) -> None:
    eps = 1e-6
    sp, ss = stage(p, "primary", st), stage(p, "secondary", st)
    for sg, nm in ((sp, "Primer"), (ss, "Sekonder")):
        if sg.r_out <= sg.r_in + 0.2:
            rep.err(f"{nm}: kanat dış yarıçapı iç yarıçaptan en az 0.2 mm büyük olmalı.")
        if sg.vtype in ("flat", "curved") and sg.throat_width() <= 0.05:
            rep.err(f"{nm}: kanatlar arası boğaz genişliği ≤ 0 (p·cos α − t = {sg.throat_width():.3f} mm). "
                    "Kanat sayısını / kalınlığını azaltın veya açıyı küçültün.")
        if sg.vtype in ("slot", "hole"):
            width = sg.w if sg.vtype == "slot" else sg.d
            if sg.n * width / max(math.cos(sg.alpha), 1e-6) >= 2 * math.pi * sg.r_in * 0.95:
                rep.err(f"{nm}: kanallar iç yarıçapta birbirine karışıyor (N·w/cos α ≥ 2πR_i).")
            if sg.vtype == "hole" and sg.d > sg.b - 0.4:
                rep.err(f"{nm}: delik çapı kanat yüksekliğine çok yakın (d ≤ b − 0.4 mm olmalı).")
            if sg.vtype == "slot" and sg.w <= 0:
                rep.err(f"{nm}: kanal genişliği pozitif olmalı.")
        if sg.vtype == "curved" and sg.t * 2 >= sg.pitch:
            rep.warn(f"{nm}: kavisli kanat kalınlığı adıma göre çok büyük.")
        if sg.offset >= sg.r_out - 1e-3:
            rep.err(f"{nm}: kanat açısı bu yarıçaplarla geometrik olarak mümkün değil.")
    if p.ven_r_in > p.prim_r_in + eps:
        rep.err("Venturi giriş yarıçapı primer kanat iç yarıçapından büyük olamaz.")
    if p.ven_r_throat > p.ven_r_in + eps:
        rep.err("Venturi boğaz yarıçapı giriş yarıçapından büyük olamaz.")
    if p.ven_lip_t > p.ven_wall_t + eps and p.ven_lip_taper > 0:
        rep.warn("Dudak kalınlığı duvar kalınlığından büyük; dudak pahı yok sayıldı.")
    if st.r_vo >= p.cup_r - 0.2:
        rep.err(f"Venturi dış yarıçapı ({st.r_vo:.2f}) kap iç yarıçapından ({p.cup_r:.2f}) en az 0.2 mm küçük olmalı "
                "(sekonder kanal kapanıyor).")
    if p.cup_r >= p.sec_r_in - 0.2:
        rep.err("Kap iç yarıçapı sekonder kanat iç yarıçapından küçük olmalı (arka plaka yüzü yok).")
    if st.r_vo >= p.sec_r_in - eps:
        rep.err("Venturi dış yarıçapı sekonder kanat iç yarıçapından küçük olmalı.")
    if st.x_ve <= st.x_s0 + (p.ven_lip_taper if st.r_lip < st.r_vo else 0.0) + 0.1:
        rep.err("Venturi çok kısa: dudak (ve pah) ayırıcı plakanın arkasında kalmalı.")
    if st.x_ve > st.x_fe - 0.05:
        rep.err("Venturi çıkışı swirl cup çıkış düzleminin (flare ucu) içinde kalmalı.")
    if p.cup_l < p.aft_t - eps:
        rep.err("Kap uzunluğu arka plaka kalınlığından küçük olamaz.")
    rf_eff, noz_on = injector(p)
    if rf_eff >= p.prim_r_in - eps:
        rep.err("Ferrule yarıçapı primer kanat iç yarıçapından küçük olmalı.")
    if noz_on:
        if p.noz_r > rf_eff + eps:
            rep.err("Nozul yarıçapı ferrule yarıçapından büyük olamaz.")
        if p.noz_l_tip > 0 and p.noz_r >= p.ven_r_throat - 0.1 and p.noz_l_tip > p.prim_b:
            rep.err("Nozul ucu venturi boğazını tıkıyor.")
        if p.noz_l_tip > p.prim_b + p.ven_l_conv + p.ven_l_throat:
            rep.warn("Nozul ucu venturi boğazından ileri uzanıyor.")
    if p.cfd_plenum and p.cfd_plenum_r <= st.r_env_max + 0.5:
        rep.err(f"Plenum yarıçapı swirler dış yarıçapından ({st.r_env_max:.2f} mm) büyük olmalı.")
    if p.cfd_chamber:
        half = p.cfd_chamber_size / 2.0
        if half <= st.r_fe_out + 0.5:
            rep.err("Yanma odası kesiti flare dış çapından büyük olmalı.")
    if p.cfd_plenum and p.cfd_chamber and st.x_fe - st.x_aft < 0.5:
        rep.err("Plenum ile yanma odası arasında en az 0.5 mm kubbe mesafesi olmalı (kap + flare uzunluğu).")
    check_fillet(p, st, rep)
    for f in corner_fillets(p, st):
        if f.clamped:
            rep.info(f"Köşe {f.key} ({f.desc}): R = {f.R_req:g} mm sığmadı, {f.R:.2f} mm kullanıldı.")
    from .jets import check_jets

    check_jets(p, st, rep)


def fillet_min_wall(p: Params, st: Stations) -> float:
    """Yuvarlatma yayı ile donanım dış yüzeyi arasındaki en küçük et kalınlığı [mm].

    Çıkış düzlemindeki (x = x_fe) zarf kenarı akış çıkışı olduğu için hesaba katılmaz.
    """
    fil = fillet_segment(st)
    if fil is None:
        return float("nan")
    q = fil.sample(64)
    env = polyline(envelope_profile(p, st, closed_bore=True))
    best = float("inf")
    for a, b in zip(env[:-1], env[1:]):
        if abs(a[0] - st.x_fe) < 1e-9 and abs(b[0] - st.x_fe) < 1e-9:
            continue  # çıkış düzlemi
        if abs(a[1]) < 1e-9 and abs(b[1]) < 1e-9:
            continue  # eksen
        ab = b - a
        L2 = float(ab @ ab)
        if L2 < 1e-18:
            continue
        t = np.clip(((q - a) @ ab) / L2, 0.0, 1.0)
        dist = np.linalg.norm(q - (a + t[:, None] * ab), axis=1)
        best = min(best, float(dist.min()))
    return best


def check_fillet(p: Params, st: Stations, rep: DesignReport) -> None:
    if st.fil_r <= 0:
        return
    n_err = sum(1 for lv, _ in rep.issues if lv == "error")
    R, d = st.fil_r, st.fil_d
    if d > p.cup_l + 1e-6:
        rep.err(f"Kap–flare yuvarlatması kap düz uzunluğuna sığmıyor: teğet uzunluğu "
                f"R_f·tan(θ/2) = {d:.2f} mm > kap uzunluğu {p.cup_l:.2f} mm.")
    if p.flare_l > 0:
        slant = p.flare_l / math.cos(p.flare_angle * DEG)
        if d > slant + 1e-6:
            rep.err(f"Kap–flare yuvarlatması flare konisine sığmıyor: teğet uzunluğu {d:.2f} mm > "
                    f"koni uzunluğu {slant:.2f} mm (R_f'yi küçültün veya L_f'yi artırın).")
    elif R > p.cup_t - 0.2 + 1e-9:
        rep.err(f"Flaresiz çıkışta dudak yuvarlatması R_f = {R:.2f} mm, kap duvar kalınlığından "
                f"({p.cup_t:.2f} mm) en az 0.2 mm küçük olmalı.")
    if sum(1 for lv, _ in rep.issues if lv == "error") > n_err:
        return
    w = fillet_min_wall(p, st)
    if w < 0.2:
        rep.err(f"Kap–flare yuvarlatmasında et kalınlığı çok ince ({w:.2f} mm < 0.2 mm). "
                "R_f'yi küçültün veya kap/flare kalınlığını artırın.")
    elif w < 0.5:
        rep.warn(f"Kap–flare yuvarlatmasında et kalınlığı {w:.2f} mm (< 0.5 mm).")


def compute(p: Params) -> DesignReport:
    rep = DesignReport()
    st = stations(p)
    check_geometry(p, st, rep)
    sp, ss = stage(p, "primary", st), stage(p, "secondary", st)

    # --- Akış özellikleri -------------------------------------------------------------
    P3 = p.op_p3 * 1e3
    T3 = p.op_t3
    rho = P3 / (R_AIR * T3)
    dP = P3 * p.op_dp / 100.0
    mu = sutherland_mu(T3)
    G = math.sqrt(2.0 * rho * dP)  # kg/m²s
    Uj = math.sqrt(2.0 * dP / rho)

    mm2 = 1e-6
    Ap, As = sp.throat_area(), ss.throat_area()
    mp = sp.cd * max(Ap, 0) * mm2 * G
    ms = ss.cd * max(As, 0) * mm2 * G
    mt = mp + ms
    g = "Geometri"
    rep.add("D_c", "Swirl cup çıkış çapı D_c = 2R_c", 2 * p.cup_r, "mm", "{:.2f}", group=g)
    rep.add("D_t", "Venturi boğaz çapı D_t", 2 * p.ven_r_throat, "mm", "{:.2f}", group=g)
    rep.add("D_ve", "Venturi çıkış çapı", 2 * st.r_ve, "mm", "{:.2f}", group=g)
    rep.add("Ld_Dt", "Venturi diverjan L_d / D_t", p.ven_l_div / (2 * p.ven_r_throat), "", "{:.3f}",
            note="SNECMA: 0.3–0.4 (tercih 1/3)", group=g)
    rep.add("AR_v", "Venturi alan oranı (çıkış/boğaz)", (st.r_ve / p.ven_r_throat) ** 2, "", "{:.3f}", group=g)
    rep.add("setback", "Venturi dudağı → flare başlangıcı", st.x_f0 - st.x_ve, "mm", "{:.2f}",
            note="+ : dudak flare'den önce", group=g)
    rep.add("D_fe", "Flare çıkış çapı", 2 * st.r_exit, "mm", "{:.2f}", group=g)
    if st.fil_r > 0:
        rep.add("R_f", "Kap–flare geçiş yarıçapı R_f", st.fil_r, "mm", "{:.2f}", group=g)
        rep.add("R_f_Dc", "R_f / D_c", st.fil_r / (2 * p.cup_r), "", "{:.3f}",
                note="Bay vd. GT2022: 4 mm / 30 mm ≈ 0.13", group=g)
        rep.add("fil_d", "Yuvarlatma teğet uzunluğu", st.fil_d, "mm", "{:.2f}", group=g)
        rep.add("fil_w", "Yuvarlatmada min. et kalınlığı", fillet_min_wall(p, st), "mm", "{:.2f}", group=g)
    rep.add("L_tot", "Toplam eksenel uzunluk", st.x_fe - st.x_front, "mm", "{:.2f}", group=g)
    fl = corner_fillets(p, st)
    if fl:
        rep.add("n_fil", "Yuvarlatılmış köşe sayısı (A/B/C/D)",
                " / ".join(str(sum(1 for f in fl if f.group == gg)) for gg in "ABCD"), "", group=g)
    if st.r_inlet_p > stage(p, "primary", st).r_out + 1e-9 or st.r_inlet_s > stage(p, "secondary", st).r_out + 1e-9:
        rep.add("gap_vl", "Kanatsız giriş boşluğu (radyal)",
                max(st.r_inlet_p - stage(p, "primary", st).r_out, st.r_inlet_s - stage(p, "secondary", st).r_out),
                "mm", "{:.2f}", group=g)
    rep.add("D_max", "En büyük dış çap", 2 * st.r_env_max, "mm", "{:.2f}", group=g)

    for sg, nm, key in ((sp, "Primer", "p"), (ss, "Sekonder", "s")):
        gg = f"{nm} kademe"
        rep.add(f"A_{key}", "Boğaz (minimum geçit) alanı A", sg.throat_area(), "mm²", "{:.2f}", group=gg)
        rep.add(f"sw_{key}", "Geçit genişliği", sg.throat_width(), "mm", "{:.3f}", group=gg)
        if sg.vtype in ("flat", "curved"):
            rep.add(f"psi_{key}", "Blokaj faktörü ψ", sg.blockage(), "", "{:.3f}", group=gg)
        if sg.vtype in ("flat", "curved"):
            try:
                span = sg.angular_span()
                rep.add(f"ovl_{key}", "Kanat örtüşme oranı Δθ/(2π/N)", span / (2 * math.pi / sg.n), "",
                        "{:.2f}", note="<1: kanatlar arası doğrudan görüş hattı", group=gg)
            except Exception:
                pass
        rep.add(f"e_{key}", "Moment kolu e = R_i sin α", sg.offset, "mm", "{:.3f}", group=gg)

    g = "Akış (ön boyutlandırma)"
    rep.add("rho", "Hava yoğunluğu ρ3", rho, "kg/m³", "{:.4f}", group=g)
    rep.add("dP", "Basınç düşümü ΔP", dP, "Pa", "{:.1f}", group=g)
    rep.add("Uj", "İdeal jet hızı √(2ΔP/ρ)", Uj, "m/s", "{:.2f}", group=g)
    rep.add("m_p", "Primer debi ṁ_p", mp * 1e3, "g/s", "{:.3f}", group=g)
    rep.add("m_s", "Sekonder debi ṁ_s", ms * 1e3, "g/s", "{:.3f}", group=g)
    rep.add("m_t", "Toplam debi ṁ", mt * 1e3, "g/s", "{:.3f}", group=g)
    rep.add("split_p", "Hava dağılımı primer / toplam", 100 * mp / mt if mt > 0 else float("nan"), "%",
            "{:.1f}", note="ODTÜ 28 %, Wang D. 2025 40 %", group=g)
    rep.add("ACd", "Etkin alan Σ C_d·A", (sp.cd * Ap + ss.cd * As), "mm²", "{:.2f}", group=g)
    rep.add("As_Ap", "Alan oranı A_s / A_p", As / Ap if Ap > 0 else float("nan"), "", "{:.2f}",
            note="Fu vd.: ≈5", group=g)
    rep.add("mp_ms", "Debi oranı ṁ_p / ṁ_s", mp / ms if ms > 0 else float("nan"), "", "{:.3f}",
            note="SNECMA: 1.1–1.2", group=g)
    # Lefebvre K_sw karşılaştırması
    AL = (p.cfd_chamber_size ** 2 if p.cfd_chamber_shape == "square" else math.pi * p.cfd_chamber_size ** 2 / 4)
    def lefebvre(A, ksw):
        if A <= 0:
            return float("nan")
        den = ksw / (A * mm2) ** 2 - 1.0 / (AL * mm2) ** 2
        return math.sqrt(2 * rho * dP / den) if den > 0 else float("nan")
    mLp, mLs = lefebvre(Ap, sp.ksw()), lefebvre(As, ss.ksw())
    rep.add("mL_t", "Lefebvre K_sw ile toplam debi", (mLp + mLs) * 1e3, "g/s", "{:.3f}",
            note=f"K_sw p={sp.ksw():.2f}, s={ss.ksw():.2f}", group=g)
    rep.add("Cd_eq_p", "Lefebvre eşdeğeri C_d (primer)", 1 / math.sqrt(sp.ksw()), "", "{:.3f}", group=g)

    # Hızlar ve Re
    At = math.pi * p.ven_r_throat ** 2 * mm2
    Ut = mp / (rho * At) if At > 0 else float("nan")
    Ac = math.pi * p.cup_r ** 2 * mm2
    Uc = mt / (rho * Ac)
    rep.add("U_t", "Venturi boğaz eksenel hızı", Ut, "m/s", "{:.2f}", group=g)
    rep.add("U_c", "Swirl cup çıkış hızı U_0", Uc, "m/s", "{:.2f}", note="Wang vd. 2007: 30 m/s", group=g)
    rep.add("Re_c", "Re (D_c, U_0)", rho * Uc * 2 * p.cup_r * 1e-3 / mu, "", "{:.0f}",
            note="Wang vd. 2007: 5.4·10⁴", group=g)
    if sp.cd * Ap > 0.9 * math.pi * p.ven_r_throat ** 2:
        rep.warn("Venturi boğazı primer kanat boğazından küçük/eşit: primer akışı venturi kısıtlıyor, "
                 "hesaplanan primer debi gerçekte daha düşük olur.")

    # --- Swirl sayıları -------------------------------------------------------------
    g = "Swirl sayıları (geometrik)"
    def S_stage(sg: StageGeom, Ae: float, Re: float) -> float:
        A = sg.throat_area()
        return Ae * sg.offset / (A * Re) if A > 0 and Re > 0 else float("nan")
    Sp_t = S_stage(sp, math.pi * p.ven_r_throat ** 2, p.ven_r_throat)
    Sp_e = S_stage(sp, math.pi * st.r_ve ** 2, st.r_ve)
    Ae_s = math.pi * (p.cup_r ** 2 - st.r_lip ** 2)
    Ss = S_stage(ss, Ae_s, p.cup_r)
    rep.add("Sp_t", "Primer S (venturi boğazında)", Sp_t, "", "{:.3f}", group=g)
    rep.add("Sp_e", "Primer S (venturi çıkışında)", Sp_e, "", "{:.3f}", note="ODTÜ: 0.65", group=g)
    rep.add("Ss", "Sekonder S (çıkış halkasında)", Ss, "", "{:.3f}", note="ODTÜ: 1.4", group=g)
    S_mw = (abs(Sp_e) * mp + abs(Ss) * ms) / mt if mt > 0 else float("nan")
    rep.add("S_mw", "Toplam S, kütle ağırlıklı (Halpin)", S_mw, "", "{:.3f}", note="ODTÜ: 1.2", group=g)
    if mt > 0:
        Gp = sp.sign * mp ** 2 * sp.offset * 1e-3 / (sp.throat_area() * mm2) if Ap > 0 else 0.0
        Gs = ss.sign * ms ** 2 * ss.offset * 1e-3 / (ss.throat_area() * mm2) if As > 0 else 0.0
        S_net = (Gp + Gs) * Ac / (mt ** 2 * p.cup_r * 1e-3)
    else:
        S_net = float("nan")
    rep.add("S_net", "Net (işaretli) S, kap çıkışında", S_net, "", "{:.3f}",
            note="CR'de kademeler birbirini sönümler", group=g)
    rep.add("rot", "Dönüş düzeni", "Karşı-dönüşlü (CR)" if sp.sign != ss.sign else "Eş-dönüşlü (CO)", "",
            group=g)

    # --- Tasarım uyarıları -------------------------------------------------------
    if math.isfinite(S_mw) and S_mw < 0.6:
        rep.warn(f"Toplam swirl sayısı {S_mw:.2f} < 0.6: merkez geri dönüş bölgesi (CTRZ) zayıf olabilir "
                 "(Litvinov vd. 2020: S > 0.6'da CRZ ve PVC oluşur).")
    if math.isfinite(Ss) and Ss > 2.5:
        rep.warn("Sekonder swirl sayısı çok yüksek (>2.5): basınç kaybı ve flare'de çeper akışı riski.")
    for sg, nm, lo, hi in ((sp, "Primer", 55, 65), (ss, "Sekonder", 60, 70)):
        a = round(sg.alpha / DEG, 6)
        if not (lo <= a <= hi):
            rep.info(f"{nm} açı {a:.0f}°, SNECMA US6035645 aralığı {lo}–{hi}° dışında (bilgi).")
    ld = p.ven_l_div / (2 * p.ven_r_throat)
    if not (0.3 - 1e-9 <= ld <= 0.4 + 1e-9):
        rep.info(f"Venturi L_d/D_t = {ld:.2f}; SNECMA önerisi 0.3–0.4 (bilgi).")
    for sg, nm in ((sp, "Primer"), (ss, "Sekonder")):
        if sg.vtype in ("flat", "curved"):
            try:
                ovl = sg.angular_span() / (2 * math.pi / sg.n)
                if ovl < 1.0:
                    rep.info(f"{nm}: kanat örtüşme oranı {ovl:.2f} < 1 — kanatlar arasında doğrudan görüş "
                             "hattı var, akış yönlendirmesi zayıflayabilir.")
            except Exception:
                pass
    if math.isfinite(rep.values.get("mp_ms", float("nan"))) and sp.sign == ss.sign:
        rep.info("Eş-dönüşlü (CO) düzen: ODTÜ çalışmalarında CO jet daha geniş açılım verir.")
    if not any(lv == "error" for lv, _ in rep.issues):
        from .jets import evaluate_jets

        evaluate_jets(p, st, rep, mt, rho, dP)
    evaluate_requirements(p, st, rep)
    return rep


# --------------------------------------------------------------------------------------
# İsterler (geometrik zarf ve çalışma zarfı)
# --------------------------------------------------------------------------------------
def min_wall(p: Params, st: Stations) -> Tuple[float, str]:
    """En ince yapısal et [mm] ve hangi eleman olduğu (venturi dudağı hariç; bkz. params.req_min_wall)."""
    walls: List[Tuple[float, str]] = [
        (float(p.front_t), "ön plaka"), (float(p.sep_t), "ayırıcı plaka"), (float(p.aft_t), "arka plaka"),
        (float(p.ven_wall_t), "venturi duvarı"), (float(p.cup_t), "kap duvarı"),
    ]
    if p.flare_l > 0:
        walls.append((float(p.flare_t), "flare"))
    if st.fil_r > 0:
        w = fillet_min_wall(p, st)
        if math.isfinite(w):
            walls.append((w, "kap–flare yuvarlatması"))
    for which, nm in (("primary", "primer"), ("secondary", "sekonder")):
        sg = stage(p, which, st)
        if sg.vtype in ("flat", "curved"):
            walls.append((sg.t, f"{nm} kanat kalınlığı"))
        else:
            width = sg.w if sg.vtype == "slot" else sg.d
            walls.append((sg.pitch * math.cos(sg.alpha) - width, f"{nm} kanallar arası et (R_i'de)"))
    from .jets import jets_active

    if jets_active(p):
        walls.append((float(p.liner_t), "liner"))
    return min(walls, key=lambda t: t[0])


REQUIREMENT_OUTPUTS = {
    # ister → (ölçülen değer anahtarı, etiket); pay anahtarı = <ister>_margin
    "req_max_od": ("D_max", "En büyük dış çap"),
    "req_max_len": ("L_tot", "Toplam eksenel uzunluk"),
    "req_min_dt": ("D_t", "Venturi boğaz çapı"),
    "req_min_wall": ("wall_min", "En küçük cidar kalınlığı"),
    "req_min_gap": ("gap_min", "En küçük geçit genişliği"),
    "req_mdot": ("m_t", "Toplam debi"),
    "req_dp": ("dp_req", "Tasarım debisi için ΔP/P3"),
    "req_swirl": ("S_mw", "Toplam swirl sayısı"),
    "req_split": ("split_p", "Primer hava payı"),
}


def evaluate_requirements(p: Params, st: Stations, rep: DesignReport) -> None:
    """İsterleri ölçülen değerlerle karşılaştırır; ihlal = uyarı (geometrik hata değildir)."""
    v = rep.values
    nan = float("nan")
    g = "İsterler (ölçülen)"
    wmin, wname = min_wall(p, st)
    rep.add("wall_min", "En küçük cidar kalınlığı", wmin, "mm", "{:.3f}", note=wname, group=g)
    gaps = [v.get("sw_p", nan), v.get("sw_s", nan)]
    rep.add("gap_min", "En küçük geçit genişliği", min(gaps), "mm", "{:.3f}",
            note="primer" if gaps[0] <= gaps[1] else "sekonder", group=g)
    m_t = v.get("m_t", nan)
    if p.get("req_mdot_on", False) and math.isfinite(m_t) and m_t > 0:
        dp_req = p.op_dp * (p.req_mdot / m_t) ** 2
        dp_note = "tasarım debisi için gereken: ΔP/P3·(ṁ_tasarım/ṁ)²"
    else:
        dp_req = float(p.op_dp)
        dp_note = "çalışma koşullarındaki ΔP/P3"
    rep.add("dp_req", "Tasarım debisi için ΔP/P3", dp_req, "%", "{:.3f}", note=dp_note, group=g)

    def num(key):
        x = v.get(key, nan)
        return float(x) if isinstance(x, (int, float)) else nan

    tol = p.req_mdot * p.req_mdot_tol / 100.0
    defs = [
        ("req_max_od", "En büyük dış çap", "mm", "max", num("D_max"), p.req_max_od, "req_max_od_on", "{:.2f}", ""),
        ("req_max_len", "En büyük eksenel uzunluk", "mm", "max", num("L_tot"), p.req_max_len, "req_max_len_on",
         "{:.2f}", ""),
        ("req_min_dt", "En küçük venturi boğaz çapı", "mm", "min", num("D_t"), p.req_min_dt, "req_min_dt_on",
         "{:.2f}", ""),
        ("req_min_wall", "En küçük cidar kalınlığı", "mm", "min", wmin, p.req_min_wall, "req_min_wall_on",
         "{:.3f}", wname),
        ("req_min_gap", "En küçük geçit genişliği", "mm", "min", num("gap_min"), p.req_min_gap, "req_min_gap_on",
         "{:.3f}", ""),
        ("req_mdot", "Tasarım hava debisi", "g/s", "range", m_t, (p.req_mdot - tol, p.req_mdot + tol),
         "req_mdot_on", "{:.3f}", f"{p.req_mdot:g} g/s ± %{p.req_mdot_tol:g}"),
        ("req_dp", "En büyük basınç düşümü ΔP/P3", "%", "max", dp_req, p.req_dp_max, "req_dp_on", "{:.3f}", dp_note),
        ("req_swirl", "Geometrik swirl sayısı S_top", "", "range", num("S_mw"), (p.req_swirl_min, p.req_swirl_max),
         "req_swirl_on", "{:.3f}", "kütle ağırlıklı (Halpin)"),
        ("req_split", "Primer hava payı", "%", "range", num("split_p"), (p.req_split_min, p.req_split_max),
         "req_split_on", "{:.1f}", ""),
    ]
    eps = 1e-9
    n_bad = 0
    for key, label, unit, kind, val, lim, flag, fmt, note in defs:
        if kind == "max":
            margin = lim - val
        elif kind == "min":
            margin = val - lim
        else:
            margin = min(val - lim[0], lim[1] - val)
        enabled = bool(p.get(flag, False))
        ok = (math.isfinite(margin) and margin >= -eps) if enabled else True
        if kind == "range" and enabled and lim[0] > lim[1] + eps:
            ok = False
        q = Requirement(key, label, unit, kind, val, lim, enabled, ok, margin, REQUIREMENT_OUTPUTS[key][0],
                        f"{key}_margin", note, fmt)
        rep.requirements.append(q)
        v[q.margin_key] = margin
        v[f"{key}_ok"] = 1 if ok else 0
        if enabled and not ok:
            n_bad += 1
            rep.warn(f"İster sağlanmıyor — {label}: {q.value_text()} {unit}, sınır {q.limit_text()} {unit} "
                     f"(pay {q.margin_text()} {unit}).")
    v["req_n_viol"] = n_bad
    v["req_all_ok"] = 1 if n_bad == 0 else 0
