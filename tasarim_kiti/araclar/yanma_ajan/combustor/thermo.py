"""Termodinamik yardımcılar (yalnız Python standart kütüphanesi).

- NASA 7 katsayılı polinomlar (GRI-Mech 3.0 termo verisi) ile N2, O2, Ar, CO2, H2O, CO, H2
  için cp(T), h(T) (oluşum entalpisi dahil, J/mol).
- CxHy yakıt + kuru hava yanması: tam yanma (fakir) ve su-gaz dengesiyle zengin ürünler.
- Adyabatik alev sıcaklığı: LHV tabanlı enerji dengesi. Ayrışma (dissociation) YOK:
  stokiyometriye yakın sıcaklıklarda gerçeğe göre ~100-250 K yüksek tahmin eder.
  Cantera kuruluysa `flame_temperature_equilibrium` kullanılabilir.

Birimler: SI (K, Pa, kg, J). Mol kesirleri boyutsuz.
"""
from __future__ import annotations

import math

R_U = 8.314462618  # J/(mol K)

# (Tmid, low[7], high[7]) — GRI-Mech 3.0
_NASA = {
    "N2": (1000.0,
           [3.298677, 1.4082404e-03, -3.963222e-06, 5.641515e-09, -2.444854e-12, -1020.8999, 3.950372],
           [2.92664, 1.4879768e-03, -5.68476e-07, 1.0097038e-10, -6.753351e-15, -922.7977, 5.980528]),
    "O2": (1000.0,
           [3.78245636, -2.99673416e-03, 9.84730201e-06, -9.68129509e-09, 3.24372837e-12, -1063.94356, 3.65767573],
           [3.28253784, 1.48308754e-03, -7.57966669e-07, 2.09470555e-10, -2.16717794e-14, -1088.45772, 5.45323129]),
    "AR": (1000.0,
           [2.5, 0.0, 0.0, 0.0, 0.0, -745.375, 4.366],
           [2.5, 0.0, 0.0, 0.0, 0.0, -745.375, 4.366]),
    "CO2": (1000.0,
            [2.35677352, 8.98459677e-03, -7.12356269e-06, 2.45919022e-09, -1.43699548e-13, -48371.9697, 9.90105222],
            [3.85746029, 4.41437026e-03, -2.21481404e-06, 5.23490188e-10, -4.72084164e-14, -48759.166, 2.27163806]),
    "H2O": (1000.0,
            [4.19864056, -2.0364341e-03, 6.52040211e-06, -5.48797062e-09, 1.77197817e-12, -30293.7267, -0.849032208],
            [3.03399249, 2.17691804e-03, -1.64072518e-07, -9.7041987e-11, 1.68200992e-14, -30004.2971, 4.9667701]),
    "CO": (1000.0,
           [3.57953347, -6.1035368e-04, 1.01681433e-06, 9.07005884e-10, -9.04424499e-13, -14344.086, 3.50840928],
           [2.71518561, 2.06252743e-03, -9.98825771e-07, 2.30053008e-10, -2.03647716e-14, -14151.8724, 7.81868772]),
    "H2": (1000.0,
           [2.34433112, 7.98052075e-03, -1.9478151e-05, 2.01572094e-08, -7.37611761e-12, -917.935173, 0.683010238],
           [3.3372792, -4.94024731e-05, 4.99456778e-07, -1.79566394e-10, 2.00255376e-14, -950.158922, -3.20502331]),
    "OH": (1000.0,
           [3.99201543, -2.40131752e-03, 4.61793841e-06, -3.88113333e-09, 1.3641147e-12, 3615.08056, -0.103925458],
           [3.09288767, 5.48429716e-04, 1.26505228e-07, -8.79461556e-11, 1.17412376e-14, 3858.657, 4.4766961]),
    "H": (1000.0,
          [2.5, 0.0, 0.0, 0.0, 0.0, 25473.6599, -0.446682853],
          [2.50000001, -2.30842973e-11, 1.61561948e-14, -4.73515235e-18, 4.98197357e-22, 25473.6599, -0.446682914]),
    "O": (1000.0,
          [3.1682671, -3.27931884e-03, 6.64306396e-06, -6.12806624e-09, 2.11265971e-12, 29122.2592, 2.05193346],
          [2.56942078, -8.59741137e-05, 4.19484589e-08, -1.00177799e-11, 1.22833691e-15, 29217.5791, 4.78433864]),
    "NO": (1000.0,
           [4.2184763, -4.638976e-03, 1.1041022e-05, -9.3361354e-09, 2.803577e-12, 9844.623, 2.2808464],
           [3.2606056, 1.1911043e-03, -4.2917048e-07, 6.9457669e-11, -4.0336099e-15, 9920.9746, 6.3693027]),
}
MW = {"OH": 17.00734, "O": 15.9994, "NO": 30.0061, "N2": 28.0134, "O2": 31.9988, "AR": 39.948, "CO2": 44.0095, "H2O": 18.01528,
      "CO": 28.0101, "H2": 2.01588, "C": 12.0107, "H": 1.00794}

# Kuru hava mol kesirleri
AIR = {"N2": 0.78084, "O2": 0.20946, "AR": 0.00934, "CO2": 0.00036}


def _coeffs(sp: str, T: float):
    tmid, lo, hi = _NASA[sp]
    return lo if T < tmid else hi


def cp_mol(sp: str, T: float) -> float:
    a = _coeffs(sp, T)
    return R_U * (a[0] + a[1] * T + a[2] * T**2 + a[3] * T**3 + a[4] * T**4)


def h_mol(sp: str, T: float) -> float:
    """Mutlak (oluşum dahil) molar entalpi, J/mol."""
    a = _coeffs(sp, T)
    return R_U * T * (a[0] + a[1] * T / 2 + a[2] * T**2 / 3 + a[3] * T**3 / 4 + a[4] * T**4 / 5 + a[5] / T)


def s_mol(sp: str, T: float) -> float:
    """Standart (1 bar) molar entropi, J/(mol K)."""
    a = _coeffs(sp, T)
    return R_U * (a[0] * math.log(T) + a[1] * T + a[2] * T**2 / 2 + a[3] * T**3 / 3 + a[4] * T**4 / 4 + a[6])


def g_mol(sp: str, T: float) -> float:
    return h_mol(sp, T) - T * s_mol(sp, T)


def mix_mw(x: dict) -> float:
    return sum(x[s] * MW[s] for s in x)


def mix_cp_mass(x: dict, T: float) -> float:
    """Karışımın kütlesel cp'si, J/(kg K)."""
    return sum(x[s] * cp_mol(s, T) for s in x) / (mix_mw(x) * 1e-3)


def mix_h_mass(x: dict, T: float) -> float:
    return sum(x[s] * h_mol(s, T) for s in x) / (mix_mw(x) * 1e-3)


def mix_R(x: dict) -> float:
    return R_U / (mix_mw(x) * 1e-3)


def gamma(x: dict, T: float) -> float:
    cp = mix_cp_mass(x, T)
    return cp / (cp - mix_R(x))


# ---------------------------------------------------------------- yakıt
class Fuel:
    """CxHy sıvı/gaz yakıt. h_c: H/C mol oranı (Jet-A ~1.92), LHV J/kg."""

    def __init__(self, name="Jet-A", hc_ratio=1.92, lhv=43.2e6, cp_liquid=2000.0, T_fuel=300.0,
                 hydrogen_mass_pct=None):
        self.name = name
        self.y = hc_ratio  # CH_y birimi başına H
        self.lhv = lhv
        self.cp_liquid = cp_liquid
        self.T_fuel = T_fuel
        self.mw_unit = MW["C"] + self.y * MW["H"]  # CH_y kg/kmol
        self.H_pct = hydrogen_mass_pct if hydrogen_mass_pct else 100 * self.y * MW["H"] / self.mw_unit

    @classmethod
    def from_dict(cls, d: dict) -> "Fuel":
        return cls(name=d.get("name", "Jet-A"), hc_ratio=d.get("hc_molar_ratio", 1.92),
                   lhv=d.get("LHV_J_kg", 43.2e6), cp_liquid=d.get("cp_liquid_J_kgK", 2000.0),
                   T_fuel=d.get("T_fuel_K", 300.0), hydrogen_mass_pct=d.get("hydrogen_mass_pct"))

    @property
    def far_stoich(self) -> float:
        """Stokiyometrik yakıt/hava kütle oranı (kuru hava)."""
        o2_per_unit = 1.0 + self.y / 4.0  # mol O2 / mol CH_y
        mol_air = o2_per_unit / AIR["O2"]
        return self.mw_unit / (mol_air * mix_mw(AIR))


def products(fuel: Fuel, far: float, K_wgs: float = 3.5) -> dict:
    """1 mol hava başına ürün molleri (normalize edilmeden döner).

    Fakir/stokiyometrik: tam yanma. Zengin: O2 sıfır; C->CO/CO2, H->H2O/H2,
    su-gaz kayma dengesi CO + H2O <-> CO2 + H2 sabit K ile.
    """
    n_air = 1.0
    n_fuel = far * mix_mw(AIR) / fuel.mw_unit  # mol CH_y / mol hava
    nC = n_fuel
    nH = n_fuel * fuel.y
    nO = 2 * AIR["O2"] + 2 * AIR["CO2"]
    p = {"N2": AIR["N2"], "AR": AIR["AR"]}
    O_needed_full = 2 * (nC + AIR["CO2"]) + nH / 2
    if nO >= O_needed_full - 1e-15:
        p["CO2"] = nC + AIR["CO2"]
        p["H2O"] = nH / 2
        p["O2"] = (nO - O_needed_full) / 2
        p["CO"] = 0.0
        p["H2"] = 0.0
    else:
        # zengin: a=CO2, b=CO, c=H2O, d=H2 ; C: a+b=Ct ; H: 2c+2d=nH ; O: 2a+b+c=nO
        Ct = nC + AIR["CO2"]
        # b = Ct - a ; c = nO - 2a - b = nO - a - Ct ; d = nH/2 - c
        # K = a*d/(b*c)
        def resid(a):
            b = Ct - a
            c = nO - a - Ct
            d = nH / 2 - c
            return a * d - K_wgs * b * c
        lo, hi = 0.0, Ct
        # a aralığını fiziksel tut: c>=0 -> a <= nO-Ct ; d>=0 -> a >= nO - Ct - nH/2
        hi = min(hi, nO - Ct)
        lo = max(lo, nO - Ct - nH / 2)
        if hi < lo:
            raise ValueError("Çok zengin karışım: oksijen CO oluşumuna yetmiyor")
        for _ in range(100):
            mid = 0.5 * (lo + hi)
            if resid(lo) * resid(mid) <= 0:
                hi = mid
            else:
                lo = mid
        a = 0.5 * (lo + hi)
        p["CO2"] = a
        p["CO"] = Ct - a
        p["H2O"] = nO - a - Ct
        p["H2"] = nH / 2 - p["H2O"]
        p["O2"] = 0.0
    return p


def normalize(n: dict) -> dict:
    tot = sum(n.values())
    return {k: v / tot for k, v in n.items() if v > 0}


def flame_temperature(fuel: Fuel, far: float, T_air: float, eta: float = 1.0) -> float:
    """Adyabatik (ayrışmasız) ürün sıcaklığı, K.

    Enerji: 1 kg hava + far kg yakıt. Isı salımı = eta * far * LHV - (zenginde yanmamış CO/H2 ısıl değeri).
    """
    if far <= 0:
        return T_air
    p = products(fuel, far)
    xp = normalize(p)
    mw_p = mix_mw(xp)
    n_air_kmol = 1.0 / mix_mw(AIR)  # kmol hava / kg hava
    # ürün kmol (1 kg hava başına)
    n_prod = sum(p.values()) * n_air_kmol
    # Isı salımı (J / kg hava)
    q = eta * far * fuel.lhv
    # zengin karışımda CO ve H2 yanmamış: ısıl değerleri düş
    lhv_co = 10.1e6 * MW["CO"]  # J/kmol
    lhv_h2 = 119.96e6 * MW["H2"]
    q -= (p.get("CO", 0) * lhv_co + p.get("H2", 0) * lhv_h2) * n_air_kmol
    # yakıt duyulur ısı (298 K'e göre)
    q += far * fuel.cp_liquid * (fuel.T_fuel - 298.15)
    # hava duyulur entalpi (298 K referans)
    h_air = (mix_h_mass(AIR, T_air) - mix_h_mass(AIR, 298.15))
    # ürünler: sum n_i [h_i(T) - h_i(298)] = h_air + q
    target = h_air + q
    def sens(T):
        return sum(p[s] * (h_mol(s, T) - h_mol(s, 298.15)) for s in p) * n_air_kmol * 1e3
    lo, hi = 250.0, 3500.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if sens(mid) < target:
            lo = mid
        else:
            hi = mid
    _ = mw_p, n_prod
    return 0.5 * (lo + hi)


def far_for_temperature(fuel: Fuel, T_out: float, T_air: float, eta: float = 1.0) -> float:
    """Verilen çıkış sıcaklığı için toplam yakıt/hava oranı (fakir dal)."""
    if T_out <= T_air:
        return 0.0
    lo, hi = 0.0, fuel.far_stoich
    if flame_temperature(fuel, hi, T_air, eta) < T_out:
        raise ValueError(f"T_out={T_out:.0f} K stokiyometrik sıcaklığın üstünde")
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if flame_temperature(fuel, mid, T_air, eta) < T_out:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def product_mix(fuel: Fuel, far: float) -> dict:
    return normalize(products(fuel, far))


def flame_temperature_equilibrium(fuel_name: str, phi: float, T_air: float, P: float):
    """Cantera kuruluysa ayrışmalı denge alev sıcaklığı (yakıt adı Cantera türü, ör. 'NC12H26').

    Cantera yoksa None döner. Genişletme noktası: kullanıcı kendi mekanizmasını bağlayabilir.
    """
    try:
        import cantera as ct  # type: ignore
    except Exception:
        return None
    gas = ct.Solution("gri30.yaml") if fuel_name in ("CH4", "H2") else None
    if gas is None:
        return None
    gas.TP = T_air, P
    gas.set_equivalence_ratio(phi, fuel_name, "O2:1.0, N2:3.76")
    gas.equilibrate("HP")
    return gas.T


# --------------------------------------------------------- taşınım özellikleri (hava ~ ürün)
def mu_air(T: float) -> float:
    """Sutherland viskozite, Pa s."""
    return 1.716e-5 * (T / 273.15) ** 1.5 * (273.15 + 110.4) / (T + 110.4)


def k_air(T: float) -> float:
    """Isıl iletkenlik, W/(m K) (Sutherland tipi)."""
    return 0.0241 * (T / 273.15) ** 1.5 * (273.15 + 194.0) / (T + 194.0)


def rho(P: float, T: float, R: float = 287.05) -> float:
    return P / (R * T)


def speed_of_sound(T: float, gam: float = 1.3, R: float = 287.05) -> float:
    return math.sqrt(gam * R * T)


# ------------------------------------------------- kimyasal denge (element potansiyeli yöntemi)
_EQ_SPECIES = ["N2", "O2", "AR", "CO2", "H2O", "CO", "H2", "OH", "H", "O", "NO"]
_ELEM = {  # C, H, O, N, Ar
    "N2": (0, 0, 0, 2, 0), "O2": (0, 0, 2, 0, 0), "AR": (0, 0, 0, 0, 1), "CO2": (1, 0, 2, 0, 0),
    "H2O": (0, 2, 1, 0, 0), "CO": (1, 0, 1, 0, 0), "H2": (0, 2, 0, 0, 0), "OH": (0, 1, 1, 0, 0),
    "H": (0, 1, 0, 0, 0), "O": (0, 0, 1, 0, 0), "NO": (0, 0, 1, 1, 0),
}


def _solve_linear(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r_: abs(M[r_][c]))
        M[c], M[p] = M[p], M[c]
        if abs(M[c][c]) < 1e-300:
            raise ZeroDivisionError
        for r_ in range(n):
            if r_ != c:
                f = M[r_][c] / M[c][c]
                for k in range(c, n + 1):
                    M[r_][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def equilibrium(fuel: Fuel, far: float, T: float, P: float) -> dict:
    """(T, P) sabitken 1 mol hava başına denge ürün molleri (11 tür, ideal gaz)."""
    n_fuel = far * mix_mw(AIR) / fuel.mw_unit
    b = [n_fuel + AIR["CO2"], n_fuel * fuel.y, 2 * AIR["O2"] + 2 * AIR["CO2"], 2 * AIR["N2"], AIR["AR"]]
    gRT = {s: g_mol(s, T) / (R_U * T) + math.log(P / 1e5) for s in _EQ_SPECIES}
    # başlangıç: ayrışmasız ürünlerden element potansiyelleri
    p0 = products(fuel, far)
    N0 = sum(p0.values())
    for _s in ("O2", "CO", "H2"):  # başlangıçta küçük ayrışma payı (stokiyometride sayısal kararlılık)
        p0[_s] = max(p0.get(_s, 0.0), 1e-3 * N0)
    def lx(s):
        return math.log(max(p0.get(s, 0.0), 1e-8 * N0) / N0)
    lO = (lx("O2") + gRT["O2"]) / 2
    lH = (lx("H2O") + gRT["H2O"] - lO) / 2
    lC = lx("CO2") + gRT["CO2"] - 2 * lO
    lN = (lx("N2") + gRT["N2"]) / 2
    lA = lx("AR") + gRT["AR"]
    lam = [lC, lH, lO, lN, lA]
    lnN = math.log(N0)
    active = [i for i in range(5) if b[i] > 1e-14]
    for _ in range(200):
        n = {}
        for s in _EQ_SPECIES:
            e = _ELEM[s]
            if any(e[i] and b[i] <= 1e-14 for i in range(5)):
                n[s] = 0.0
                continue
            arg = -gRT[s] + sum(e[i] * lam[i] for i in range(5)) + lnN
            n[s] = math.exp(min(arg, 50.0))
        N = math.exp(lnN)
        F = [sum(_ELEM[s][i] * n[s] for s in n) - b[i] for i in active] + [sum(n.values()) - N]
        k = len(active)
        J = [[0.0] * (k + 1) for _ in range(k + 1)]
        for a_, i in enumerate(active):
            for c_, j in enumerate(active):
                J[a_][c_] = sum(_ELEM[s][i] * _ELEM[s][j] * n[s] for s in n)
            J[a_][k] = sum(_ELEM[s][i] * n[s] for s in n)
            J[k][a_] = J[a_][k]
        J[k][k] = sum(n.values()) - N
        try:
            d = _solve_linear(J, [-f for f in F])
        except ZeroDivisionError:
            break
        mx = max(abs(x) for x in d)
        sc = 1.0 if mx < 2.0 else 2.0 / mx
        for a_, i in enumerate(active):
            lam[i] += sc * d[a_]
        lnN += sc * d[k]
        if mx < 1e-10:
            break
    else:
        raise RuntimeError(f"Denge çözümü yakınsamadı (far={far}, T={T})")
    return n


def _h_reactants(fuel: Fuel, far: float, T_air: float) -> float:
    """1 mol hava başına reaktan mutlak entalpisi, J. Yakıt oluşum entalpisi LHV'den türetilir."""
    n_fuel = far * mix_mw(AIR) / fuel.mw_unit
    h_air = sum(AIR[s] * h_mol(s, T_air) for s in AIR)
    hf_unit = h_mol("CO2", 298.15) + fuel.y / 2 * h_mol("H2O", 298.15) + fuel.lhv * fuel.mw_unit * 1e-3
    hf_unit += fuel.cp_liquid * fuel.mw_unit * 1e-3 * (fuel.T_fuel - 298.15)
    return h_air + n_fuel * hf_unit


_EQ_CACHE = {}


def flame_temperature_eq(fuel: Fuel, far: float, T_air: float, P: float) -> float:
    """Ayrışmalı (denge) adyabatik alev sıcaklığı, K. Sonuçlar önbelleklenir."""
    key = (fuel.name, fuel.y, fuel.lhv, round(far, 6), round(T_air, 1), round(P, -2))
    if key in _EQ_CACHE:
        return _EQ_CACHE[key]
    if far <= 0:
        return T_air
    h0 = _h_reactants(fuel, far, T_air)
    def resid(T):
        n = equilibrium(fuel, far, T, P)
        return sum(n[s] * h_mol(s, T) for s in n) - h0
    lo, hi = max(T_air, 300.0), 3400.0
    T_guess = flame_temperature(fuel, far, T_air)
    lo, hi = max(lo, T_guess - 700.0), min(hi, T_guess + 50.0)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if resid(mid) < 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 0.05:
            break
    T = 0.5 * (lo + hi)
    _EQ_CACHE[key] = T
    return T


USE_EQUILIBRIUM = True


def T_flame(fuel: Fuel, far: float, T_air: float, P: float | None = None) -> float:
    """Tasarım modüllerinin kullandığı alev sıcaklığı: P verilirse ve USE_EQUILIBRIUM ise denge."""
    if P is not None and USE_EQUILIBRIUM:
        return flame_temperature_eq(fuel, far, T_air, P)
    return flame_temperature(fuel, far, T_air)
