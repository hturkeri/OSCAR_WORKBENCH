"""Malzeme özellikleri (data/materials.json), Larson-Miller sürünme ve LCF (Manson evrensel eğimler)."""
from __future__ import annotations

import math

from ..common import bisect, interp, load_data

LMP_C = 20.0


class Material:
    def __init__(self, name: str):
        db = load_data("materials.json")
        if name not in db:
            raise KeyError(f"Malzeme bulunamadı: {name}. Seçenekler: {[k for k in db if not k.startswith('_')]}")
        self.name = name
        self.d = db[name]

    def E(self, T):
        return interp(self.d["E"], T)

    def alpha(self, T):
        return interp(self.d["alpha"], T)

    def k(self, T):
        return interp(self.d["k"], T)

    def sy(self, T):
        return max(interp(self.d["sigma_y"], T), 1e6)

    def su(self, T):
        return max(interp(self.d["sigma_u"], T), 1e6)

    @property
    def nu(self):
        return self.d["nu"]

    @property
    def rho(self):
        return self.d["rho"]

    # -------- sürünme
    def _lmp_table(self):
        return sorted([(T * (LMP_C + 3.0), s) for T, s in self.d["rupture_1000h"]])

    def rupture_life_h(self, sigma: float, T: float) -> dict:
        """Larson-Miller: LMP = T (C + log10 t_r). Tablo 1000 h kopma verisinden türetilir."""
        tab = self._lmp_table()
        # LMP-log(sigma) doğrusal (sigma azaldıkça LMP artar)
        pts = sorted([(math.log(s), lmp) for lmp, s in tab])
        ls = math.log(max(sigma, 1e3))
        lmp = interp(pts, ls)
        extrap = not (pts[0][0] <= ls <= pts[-1][0])
        t_r = 10 ** (lmp / T - LMP_C)
        return {"LMP": lmp, "t_r_h": t_r, "ekstrapolasyon": extrap}

    # -------- düşük çevrim yorulması
    def lcf_cycles(self, d_eps: float, T: float) -> float:
        """Modifiye evrensel eğimler (Muralidharan & Manson 1988):
        d_eps = 0.623 (su/E)^0.832 N^-0.09 + 0.0196 eps_f^0.155 (su/E)^-0.53 N^-0.56
        """
        su, E, ef = self.su(T), self.E(T), self.d.get("eps_f", 0.3)

        def f(logN):
            N = 10 ** logN
            return 0.623 * (su / E) ** 0.832 * N**-0.09 + 0.0196 * ef**0.155 * (su / E) ** -0.53 * N**-0.56 - d_eps
        if f(9) > 0:
            return 1e9
        if f(0) < 0:
            return 1.0
        return 10 ** bisect(f, 0, 9, tol=1e-6)
