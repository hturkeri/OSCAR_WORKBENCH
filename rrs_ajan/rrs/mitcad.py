"""Swirler tasarımından MitCad betiği: donanım katısı, tek sektör CFD akış hacmi ve adlandırılmış yüzler.

İki geçiş (her ikisi de `mitcad-cli run`):
  1. `cizim_betigi`  : meridyen profiller (Swirler Designer design.py ile birebir aynı), kanat/kanal desenleri,
                       köşe yuvarlatmaları, nozul, plenum, can odası, sektör kesimi → tasarim.mitcad;
                       aynı çağrıda akış gövdesinin yüzleri sorgulanır (`faces` + geometri).
  2. `yuz_betigi`    : sorgu cevabı `yuzleri_siniflandir` ile yamalara ayrılır (inlet, outlet, periodic_1/2,
                       wall_swirler, wall_nozzle, wall_plenum, wall_chamber); her yama bir yüz seçim kümesi olur ve
                       STEP dışa aktarımı yüz adlarını yazar (ADVANCED_FACE('<yama>')) → polyMesher `label`.

Koordinatlar Swirler Designer ile aynıdır: +X eksen (akış), meridyen düzlemi XY (r = +Y), mm. MitCad açıları radyan.
"""
from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .yollar import mitcad_cli, swirler_ice_aktar

TOL = 1e-3
YAMALAR = ("inlet", "outlet", "periodic_1", "periodic_2", "wall_swirler", "wall_nozzle", "wall_plenum",
           "wall_chamber")


# ----------------------------------------------------------------------------------------- kroki
class Kroki:
    """Tek bir MitCad krokisi (sketch). Noktalar ve eğriler tek kimlik uzayında: p<n>, c<n>."""

    def __init__(self, plane="xy"):
        self.plane = plane
        self.entities: list[dict] = []
        self._n = 0
        self._noktalar: list[tuple[float, float, str]] = []
        self._egriler: list[dict] = []   # {"id", "bas", "son", "kapali"}

    def _yeni(self, onek):
        self._n += 1
        return f"{onek}{self._n}"

    def nokta(self, u: float, v: float, tol: float = 1e-9) -> str:
        for (a, b, pid) in self._noktalar:
            if abs(a - u) <= tol and abs(b - v) <= tol:
                return pid
        pid = self._yeni("p")
        self.entities.append({"id": pid, "type": "point", "at": [float(u), float(v)]})
        self._noktalar.append((float(u), float(v), pid))
        return pid

    def cizgi(self, a, b) -> str:
        pa, pb = self.nokta(*a), self.nokta(*b)
        cid = self._yeni("c")
        self.entities.append({"id": cid, "type": "line", "start": pa, "end": pb})
        self._egriler.append({"id": cid, "bas": pa, "son": pb})
        return cid

    def yay(self, a, b, merkez) -> str:
        """a → b kısa yoldan dairesel yay; MitCad yayı saat yönü tersidir, gerekirse uçlar yer değiştirir."""
        cx, cy = merkez
        a0 = math.atan2(a[1] - cy, a[0] - cx)
        a1 = math.atan2(b[1] - cy, b[0] - cx)
        da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        if da < 0:
            a, b = b, a
        pa, pb, pc = self.nokta(*a), self.nokta(*b), self.nokta(cx, cy)
        cid = self._yeni("c")
        self.entities.append({"id": cid, "type": "arc", "center": pc, "start": pa, "end": pb})
        self._egriler.append({"id": cid, "bas": pa, "son": pb})
        return cid

    def ceyrek_elips(self, a, b, merkez, yx: float, yr: float) -> str:
        """Venturi çan ağzı: merkez + (−yx cos, −yr sin) — design.Seg('ellipse') ile aynı (φ: π → 3π/2, CCW)."""
        cx, cy = merkez
        pa, pb, pc = self.nokta(*a), self.nokta(*b), self.nokta(cx, cy)
        major = self.nokta(cx + yx, cy) if yx >= yr else self.nokta(cx, cy + yr)
        cid = self._yeni("c")
        self.entities.append({"id": cid, "type": "elliptical_arc", "center": pc, "major": major,
                              "minor_radius": float(min(yx, yr)), "start": pa, "end": pb})
        self._egriler.append({"id": cid, "bas": pa, "son": pb})
        return cid

    def egri_spline(self, noktalar) -> str:
        pts = [self.nokta(float(u), float(v)) for u, v in noktalar]
        cid = self._yeni("c")
        self.entities.append({"id": cid, "type": "fitted_spline", "points": pts})
        self._egriler.append({"id": cid, "bas": pts[0], "son": pts[-1]})
        return cid

    def bolge(self) -> str:
        """Tek kapalı döngünün profil bölgesi anahtarı: r{c3[c2,c4],...} (core/model-base/src/topo.rs)."""
        uc: dict[str, list[str]] = {}
        for e in self._egriler:
            uc.setdefault(e["bas"], []).append(e["id"])
            uc.setdefault(e["son"], []).append(e["id"])
        parcalar = []
        for e in self._egriler:
            bas = sorted((c for c in uc[e["bas"]] if c != e["id"]), key=lambda c: int(c[1:]))
            son = sorted((c for c in uc[e["son"]] if c != e["id"]), key=lambda c: int(c[1:]))
            parcalar.append((int(e["id"][1:]), f"{e['id']}[{'+'.join(bas) or '-'},{'+'.join(son) or '-'}]"))
        return "r{" + ",".join(s for _, s in sorted(parcalar)) + "}"

    def tanim(self) -> dict:
        return {"type": "sketch", "plane": self.plane, "entities": self.entities}


def segmentlerden_kroki(segs) -> Kroki:
    """design.Seg listesi (x, r) → XY düzleminde kapalı kroki."""
    k = Kroki("xy")
    for s in segs:
        if s.kind == "line":
            k.cizgi(s.p0, s.p1)
        elif s.kind == "arc":
            k.yay(s.p0, s.p1, s.center)
        elif s.kind == "ellipse":
            k.ceyrek_elips(s.p0, s.p1, s.center, s.ax, s.ar)
        else:  # pragma: no cover
            raise ValueError(s.kind)
    return k


def yz(pt) -> list[float]:
    """Swirler (y, z) → MitCad YZ krokisi (u, v) = (−z, y)."""
    return [-float(pt[1]), float(pt[0])]


# ----------------------------------------------------------------------------------------- betik
@dataclass
class Betik:
    komutlar: list = field(default_factory=list)
    n: int = 0
    govdeler: dict = field(default_factory=dict)

    def ozellik(self, tanim: dict, ad: str) -> str:
        self.n += 1
        uid = f"F{self.n}"
        self.komutlar.append({"cmd": "add_feature", "uid": uid, "name": ad, "def": tanim})
        return uid

    def kroki(self, k: Kroki, ad: str) -> tuple[str, str]:
        return self.ozellik(k.tanim(), ad), k.bolge()

    def dondur(self, segs_veya_kroki, ad: str, aci: dict | None = None, op: str = "new_body",
               katilan=None) -> str:
        k = segs_veya_kroki if isinstance(segs_veya_kroki, Kroki) else segmentlerden_kroki(segs_veya_kroki)
        sid, reg = self.kroki(k, f"{ad}_kroki")
        t = {"type": "revolve", "profiles": [{"sketch": sid, "region": reg}], "axis": "x",
             "extent": aci or {"type": "full"}, "operation": op}
        if katilan:
            t["participants"] = list(katilan)
        uid = self.ozellik(t, ad)
        return f"{uid}.b0"

    def silindir_x(self, x0: float, x1: float, r: float, ad: str) -> str:
        t = {"type": "cylinder", "plane": {"origin": [float(x0), 0.0, 0.0], "normal": [1.0, 0.0, 0.0],
                                           "x_axis": [0.0, 1.0, 0.0]},
             "center": [0.0, 0.0], "diameter": 2.0 * float(r), "height": float(x1 - x0), "operation": "new_body"}
        return f"{self.ozellik(t, ad)}.b0"

    def birlestir(self, hedef: str, araclar, islem: str, ad: str, araclari_tut: bool = False) -> None:
        araclar = [a for a in araclar if a]
        if not araclar:
            return
        self.ozellik({"type": "combine", "target": hedef, "tools": araclar, "operation": islem,
                      "keep_tools": araclari_tut}, ad)


def _halka(x0, x1, r0, r1) -> Kroki:
    k = Kroki("xy")
    k.cizgi((x0, r0), (x1, r0))
    k.cizgi((x1, r0), (x1, r1))
    k.cizgi((x1, r1), (x0, r1))
    k.cizgi((x0, r1), (x0, r0))
    return k


def kanat_kesiti(sg) -> dict:
    """design.passage_element ile aynı kesit (θ = 0 kopyası): {"tur", "cokgen"|("a","b")|("bas","son","d")}."""
    ov = 0.5
    span = sg.r_out - sg.r_in
    ext_out = 0.25 * span + 1.0
    lam_c = sg.r_in * math.cos(sg.alpha)
    if sg.vtype in ("slot", "hole"):
        h = 0.5 * (sg.w if sg.vtype == "slot" else sg.d)
        want = h * math.tan(sg.alpha) + 0.6
    else:
        want = min(0.6, 0.2 * sg.r_in)
    ext_in = max(0.0, min(want, 0.9 * lam_c))
    x0, uz = sg.x0 - ov, (sg.x1 - sg.x0) + 2 * ov
    if sg.vtype == "curved":
        a, b = sg.section_outline(ext_in, ext_out, n=41, thickness=sg.t)
        return {"tur": "curved", "a": a, "b": b, "x0": x0, "uz": uz}
    c = sg.camber(2, ext_in=ext_in, ext_out=ext_out)
    if sg.vtype in ("flat", "slot"):
        width = sg.t if sg.vtype == "flat" else sg.w
        d = c[-1] - c[0]
        d = d / np.linalg.norm(d)
        nrm = np.array([-d[1], d[0]])
        h = 0.5 * width
        poly = np.array([c[0] + h * nrm, c[-1] + h * nrm, c[-1] - h * nrm, c[0] - h * nrm])
        return {"tur": sg.vtype, "cokgen": poly, "x0": x0, "uz": uz}
    return {"tur": "hole", "bas": c[0], "son": c[-1], "d": sg.d, "xm": 0.5 * (sg.x0 + sg.x1)}


def _kanat_ozelligi(b: Betik, sg, kesit: dict, hedef_govde: str, ad: str) -> str:
    """Kanadı (ya da kanal/deliği) hedef gövdeden kesen tek özellik; uid döner."""
    if kesit["tur"] == "hole":
        s, e = kesit["bas"], kesit["son"]
        d = np.array(e) - np.array(s)
        L = float(np.linalg.norm(d))
        d = d / L
        t = {"type": "cylinder",
             "plane": {"origin": [float(kesit["xm"]), float(s[0]), float(s[1])], "normal": [0.0, float(d[0]), float(d[1])],
                       "x_axis": [1.0, 0.0, 0.0]},
             "center": [0.0, 0.0], "diameter": float(kesit["d"]), "height": L, "operation": "cut",
             "participants": [hedef_govde]}
        return b.ozellik(t, ad)
    k = Kroki("yz")
    if kesit["tur"] == "curved":
        a, bb = kesit["a"], kesit["b"]
        k.egri_spline([yz(q) for q in a])
        k.cizgi(yz(a[-1]), yz(bb[-1]))
        k.egri_spline([yz(q) for q in bb[::-1]])
        k.cizgi(yz(bb[0]), yz(a[0]))
    else:
        poly = kesit["cokgen"]
        for i in range(len(poly)):
            k.cizgi(yz(poly[i]), yz(poly[(i + 1) % len(poly)]))
    sid, reg = b.kroki(k, f"{ad}_kroki")
    t = {"type": "extrude", "profiles": [{"sketch": sid, "region": reg}],
         "start": {"type": "offset", "offset": float(kesit["x0"])},
         "extent": {"type": "distance", "distance": float(kesit["uz"])},
         "operation": "cut", "participants": [hedef_govde]}
    return b.ozellik(t, ad)


def kademe_gecitleri(b: Betik, sg, ad: str) -> str:
    """Kademe halkasındaki akış geçitleri gövdesi (design.stage_fluid karşılığı)."""
    halka = _halka(sg.x0, sg.x1, sg.r_in, sg.r_out)
    kesit = kanat_kesiti(sg)
    if sg.vtype in ("flat", "curved"):
        gecit = b.dondur(halka, f"{ad}_halka")
        uid = _kanat_ozelligi(b, sg, kesit, gecit, f"{ad}_kanat")
    else:
        gecit = b.dondur(halka, f"{ad}_halka")
        malzeme = b.dondur(_halka(sg.x0, sg.x1, sg.r_in, sg.r_out), f"{ad}_halka_malzeme")
        uid = _kanat_ozelligi(b, sg, kesit, malzeme, f"{ad}_kanal")
    b.ozellik({"type": "circular_pattern", "objects": {"type": "features", "features": [uid]}, "axis": "x",
               "quantity": int(sg.n), "angle": 2 * math.pi, "symmetric": False}, f"{ad}_desen")
    if sg.vtype not in ("flat", "curved"):
        b.birlestir(gecit, [malzeme], "cut", f"{ad}_gecit")   # geçit = halka − (halka − kanallar)
    if sg.r_inlet > sg.r_out + 1e-6:
        bos = b.dondur(_halka(sg.x0, sg.x1, sg.r_out, sg.r_inlet), f"{ad}_kanatsiz_bosluk")
        b.birlestir(gecit, [bos], "join", f"{ad}_bosluk_birlesim")
    return gecit


# ----------------------------------------------------------------------------------------- sektör
def sektor_acisi(p: dict) -> float:
    """Tek sektör açısı [derece] = 360 / ebob(N_p, N_s)."""
    return 360.0 / math.gcd(int(p["prim_n"]), int(p["sec_n"]))


def _kenar_acilari(sg, n_ornek: int = 400) -> np.ndarray:
    """Kanat/kanal kesitinin halka sınırlarını (R_i ve R_o çemberleri) kestiği noktaların açıları [rad].

    Bunlar 3B'de kanat yüzlerinin halka yüzleriyle buluştuğu eksenel kenarlardır; periyodik düzlem bunlara yakın
    geçerse ince şeritler (sliver) oluşur.
    """
    kesit = kanat_kesiti(sg)
    if kesit["tur"] == "curved":
        a, b = kesit["a"], kesit["b"]
        hatlar = [a, b, np.array([a[-1], b[-1]]), np.array([b[0], a[0]])]
    elif kesit["tur"] == "hole":
        s, e = np.array(kesit["bas"]), np.array(kesit["son"])
        d = (e - s) / np.linalg.norm(e - s)
        nrm = np.array([-d[1], d[0]]) * 0.5 * kesit["d"]
        hatlar = [np.array([s + nrm, e + nrm]), np.array([s - nrm, e - nrm]), np.array([s, e])]
    else:
        poly = kesit["cokgen"]
        hatlar = [np.array([poly[i], poly[(i + 1) % len(poly)]]) for i in range(len(poly))]
    acilar = []
    for h in hatlar:
        t = np.linspace(0.0, 1.0, n_ornek)
        seg = np.vstack([np.interp(np.linspace(0, len(h) - 1, n_ornek * (len(h) - 1) + 1), np.arange(len(h)), h[:, j])
                         for j in range(2)]).T if len(h) > 2 else h[0] + t[:, None] * (h[1] - h[0])
        r = np.hypot(seg[:, 0], seg[:, 1])
        for R in (sg.r_in, sg.r_out):
            f = r - R
            idx = np.nonzero(np.sign(f[:-1]) * np.sign(f[1:]) < 0)[0]
            for i in idx:
                w = f[i] / (f[i] - f[i + 1])
                q = seg[i] + w * (seg[i + 1] - seg[i])
                acilar.append(math.atan2(q[1], q[0]))
    return np.array(acilar)


def sektor_baslangici(p: dict, adim_derece: float = 0.05) -> dict:
    """Periyodik düzlemlerin kanat kenarlarından en uzak olduğu başlangıç açısı φ0 (derece).

    Eğik kanatlı radyal swirler'da eksenden geçen bir düzlem genellikle kanatları keser (bu geçerlidir: periyodik
    yüzlerde kanat izleri delik olur); kaçınılması gereken, düzlemin kanatların halka yüzleriyle buluştuğu eksenel
    kenarlara yakın geçmesidir. Kenar açıları kanat adımına göre (mod 2π/N) alınır; φ0 iki kademede de en yakın
    kenara açısal uzaklığı en büyükleyen değerdir (θ iki adımın katı olduğundan φ0 + θ aynı uzaklıktadır).
    """
    design, params, _ = swirler_ice_aktar()
    pp = params.coerce(p)
    st = design.stations(pp)
    kademeler = [design.stage(pp, w, st) for w in ("primary", "secondary")]
    theta = math.radians(sektor_acisi(p))
    aday = np.radians(np.arange(0.0, math.degrees(theta), adim_derece))
    en_kotu = np.full(aday.shape, np.inf)
    for sg in kademeler:
        pitch = 2 * math.pi / sg.n
        ang = np.mod(_kenar_acilari(sg), pitch)
        fark = np.abs(np.mod(aday[:, None] - ang[None, :] + 0.5 * pitch, pitch) - 0.5 * pitch)
        en_kotu = np.minimum(en_kotu, fark.min(axis=1))
    i = int(np.argmax(en_kotu))
    return {"phi0_derece": float(np.degrees(aday[i])), "sektor_derece": float(np.degrees(theta)),
            "en_yakin_kanat_kenari_derece": float(np.degrees(en_kotu[i])), "adim_derece": adim_derece}


# ----------------------------------------------------------------------------------------- 1. geçiş
def cizim_betigi(p: dict, cikti_dizini, sektor: bool = True) -> dict:
    """1. geçiş betiği. Döner {"betik": [...], "govdeler": {...}, "sektor": {...}, "istasyonlar": {...}}."""
    design, params, _ = swirler_ice_aktar()
    pp = params.coerce(p)
    st = design.stations(pp)
    rep = design.compute(pp)
    hatalar = [m for lv, m in rep.issues if lv == "error"]
    if hatalar:
        raise ValueError("tasarımda geometrik hata var: " + "; ".join(hatalar))
    if pp.get("jet_enable"):
        raise ValueError("tek sektör betiği yanma odası jet deliklerini desteklemiyor (jet_enable kapalı olmalı)")
    if pp.cfd_chamber and pp.cfd_chamber_shape != "round":
        raise ValueError("tek sektör can analizi dairesel oda ister (kural ME-04)")
    cd = Path(cikti_dizini)
    b = Betik()
    g = b.govdeler
    # iç akış çekirdeği ve zarf
    g["akis"] = b.dondur(design.fluid_profile(pp, st), "ic_akis")
    g["zarf"] = b.dondur(design.envelope_profile(pp, st), "zarf")
    gp = kademe_gecitleri(b, design.stage(pp, "primary", st), "primer")
    gs = kademe_gecitleri(b, design.stage(pp, "secondary", st), "sekonder")
    # köşe yuvarlatmaları (meridyende analitik; döndürülür)
    fil = design.corner_fillets(pp, st)
    hedefler: dict[str, list] = {"fluid_add": [], "fluid_remove": [], "env_add": [], "env_remove": []}
    for f in fil:
        hedefler[f.target].append(b.dondur(f.segments(), f"yuv_{f.key}"))
    b.birlestir(g["akis"], hedefler["fluid_remove"], "cut", "akis_yuv_cikar")
    b.birlestir(g["zarf"], hedefler["env_remove"], "cut", "zarf_yuv_cikar")
    b.birlestir(g["zarf"], hedefler["env_add"], "join", "zarf_yuv_ekle")
    b.birlestir(g["akis"], [gp, gs] + hedefler["fluid_add"], "join", "akis_birlesim")
    # donanım = zarf − akış (akış gövdesi korunur)
    b.birlestir(g["zarf"], [g["akis"]], "cut", "donanim", araclari_tut=True)
    g["donanim"] = g.pop("zarf")
    rf, nozul_var = design.injector(pp)
    if nozul_var:
        g["nozul"] = b.silindir_x(st.x_front, st.x_p0 + max(pp.noz_l_tip, 0.0), pp.noz_r, "nozul")
        if pp.noz_l_tip > 1e-6:
            b.birlestir(g["akis"], [g["nozul"]], "cut", "akis_nozul", araclari_tut=True)
    yol_donanim = cd / "swirler_donanim.step"
    disa = [{"cmd": "export", "path": str(yol_donanim), "bodies": [g["donanim"]] + ([g["nozul"]] if nozul_var else [])}]
    # CFD alanı: plenum + iç akış + can odası
    if pp.cfd_plenum:
        kapali = b.dondur(design.envelope_profile(pp, st, closed_bore=True), "zarf_kapali")
        rem = [b.dondur(f.segments(), f"yuvk_{f.key}") for f in fil if f.target == "env_remove"]
        add = [b.dondur(f.segments(), f"yuvk_{f.key}") for f in fil if f.target == "env_add"]
        b.birlestir(kapali, rem, "cut", "zarf_kapali_yuv_cikar")
        b.birlestir(kapali, add, "join", "zarf_kapali_yuv_ekle")
        plenum = b.silindir_x(st.x_in, st.x_aft, pp.cfd_plenum_r, "plenum")
        b.birlestir(plenum, [kapali], "cut", "plenum_zarf")
    else:
        plenum = None
    oda = b.silindir_x(st.x_fe, st.x_out, 0.5 * pp.cfd_chamber_size, "yanma_odasi") if pp.cfd_chamber else None
    b.birlestir(g["akis"], [plenum, oda], "join", "cfd_alani")
    g["cfd"] = g["akis"]
    sek = {"sektor_derece": 360.0, "phi0_derece": 0.0}
    if sektor:
        sek = sektor_baslangici(pp)
        R = max(pp.cfd_plenum_r, 0.5 * pp.cfd_chamber_size, st.r_env_max) + 5.0
        x0, x1 = st.x_in - 1.0, st.x_out + 1.0
        if sek["sektor_derece"] < 360.0 - 1e-9:
            kama = b.dondur(_halka(x0, x1, 0.0, R), "sektor_kama",
                            aci={"type": "two_sides", "angle1": math.radians(sek["phi0_derece"] + sek["sektor_derece"]),
                                 "angle2": -math.radians(sek["phi0_derece"])})
            b.birlestir(g["cfd"], [kama], "intersect", "sektor")
    istasyon = {k: float(getattr(st, k)) for k in ("x_in", "x_front", "x_p0", "x_p1", "x_s0", "x_s1", "x_aft", "x_fe",
                                                   "x_out", "r_env_max")}
    istasyon.update({"plenum_r": float(pp.cfd_plenum_r) if pp.cfd_plenum else None,
                     "oda_r": 0.5 * float(pp.cfd_chamber_size) if pp.cfd_chamber else None,
                     "nozul_r": float(pp.noz_r) if nozul_var else None,
                     "nozul_x1": float(st.x_p0 + max(pp.noz_l_tip, 0.0)) if nozul_var else None})
    return {"betik": b.komutlar + disa, "govdeler": dict(g), "sektor": sek, "istasyonlar": istasyon,
            "sorgu": {"query": "faces", "body": g["cfd"], "geometry": True}}


# ----------------------------------------------------------------------------------------- sınıflandırma
def _rmax_kutu(bb) -> float:
    return max(abs(bb["min"][1]), abs(bb["max"][1]), abs(bb["min"][2]), abs(bb["max"][2]))


def yuzleri_siniflandir(yuzler: list[dict], ist: dict, sek: dict, tol: float = TOL) -> dict:
    """MitCad `faces` sorgusu (geometry: true) cevabı → {yama: [yüz adı, ...]}.

    Kurallar Swirler Designer geometry.classify_patches ile aynıdır; ek olarak eksenden geçen (normali X'e dik,
    düzlemi eksenden geçen) düzlemler periyodik yüzlerdir: φ0'daki periodic_1, φ0 + θ'daki periodic_2.
    """
    sonuc: dict[str, list] = {y: [] for y in YAMALAR}
    phi0 = math.radians(sek.get("phi0_derece", 0.0))
    phi1 = phi0 + math.radians(sek.get("sektor_derece", 360.0))
    for f in yuzler:
        ad = (f.get("names") or [None])[0]
        bb = f.get("bbox") or {}
        if not ad or not bb:
            continue
        xmin, xmax = bb["min"][0], bb["max"][0]
        yuzey = f.get("surface")
        n = f.get("normal")
        ax = f.get("axis")
        duzlem_x = yuzey == "plane" and n is not None and abs(abs(n[0]) - 1.0) < 1e-6
        silindir_x = yuzey == "cylinder" and ax is not None and abs(abs(ax[0]) - 1.0) < 1e-6
        rad = f.get("radius")
        yama = "wall_swirler"
        if ist.get("plenum_r") and duzlem_x and abs(xmin - ist["x_in"]) < tol and abs(xmax - ist["x_in"]) < tol:
            yama = "inlet"
        elif ist.get("oda_r") and duzlem_x and abs(xmin - ist["x_out"]) < tol and abs(xmax - ist["x_out"]) < tol:
            yama = "outlet"
        elif yuzey == "plane" and n is not None and abs(n[0]) < 1e-6 and \
                np.linalg.norm(f.get("origin") or [1, 1, 1]) < tol:
            yc = 0.5 * (bb["min"][1] + bb["max"][1])
            zc = 0.5 * (bb["min"][2] + bb["max"][2])
            phi = math.atan2(zc, yc)
            d0 = abs((phi - phi0 + math.pi) % (2 * math.pi) - math.pi)
            d1 = abs((phi - phi1 + math.pi) % (2 * math.pi) - math.pi)
            yama = "periodic_1" if d0 <= d1 else "periodic_2"
        elif ist.get("plenum_r") and ((silindir_x and abs(rad - ist["plenum_r"]) < tol) or
                                      (duzlem_x and abs(xmin - ist["x_aft"]) < tol and abs(xmax - ist["x_aft"]) < tol)):
            yama = "wall_plenum"
        elif ist.get("oda_r") and xmin >= ist["x_fe"] - tol:
            yama = "wall_chamber"
        elif ist.get("nozul_r") and xmin >= ist["x_p0"] - tol and xmax <= ist["nozul_x1"] + tol and \
                ((silindir_x and rad <= ist["nozul_r"] + tol) or (duzlem_x and _rmax_kutu(bb) <= ist["nozul_r"] + tol)):
            yama = "wall_nozzle"
        sonuc[yama].append(ad)
    return {k: v for k, v in sonuc.items() if v}


def yuz_betigi(govde: str, yamalar: dict, step_yolu) -> list[dict]:
    """2. geçiş: her yama bir yüz seçim kümesi, sonra yalnız CFD gövdesi adlı yüzlerle STEP'e."""
    kom = []
    for ad, yuzler in yamalar.items():
        kom.append({"cmd": "add_selection_set", "name": ad,
                    "members": [{"body": govde, "face": y} for y in yuzler]})
    kom.append({"cmd": "export", "path": str(step_yolu), "bodies": [govde]})
    return kom


# ----------------------------------------------------------------------------------------- çalıştırma
def _calistir(cli: str, betik: Path, cwd: Path, ek: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([cli, "run", str(betik)] + ek, cwd=str(cwd), capture_output=True, text=True)


def ciz(p: dict, cikti_dizini, sektor: bool = True, cli: str | None = None, yalniz_betik: bool = False) -> dict:
    """Tam akış: betikleri yazar; mitcad-cli varsa çalıştırır, yüzleri sınıflandırır, adlı STEP üretir."""
    cd = Path(cikti_dizini)
    cd.mkdir(parents=True, exist_ok=True)
    c = cizim_betigi(p, cd, sektor)
    (cd / "mitcad_cizim.json").write_text(json.dumps(c["betik"], indent=1), encoding="utf-8")
    (cd / "mitcad_sorgu.json").write_text(json.dumps(c["sorgu"]), encoding="utf-8")
    (cd / "mitcad_meta.json").write_text(json.dumps({k: c[k] for k in ("govdeler", "sektor", "istasyonlar")},
                                                    indent=1), encoding="utf-8")
    sonuc = {"durum": "betik_yazildi", "betik": str(cd / "mitcad_cizim.json"), "govdeler": c["govdeler"],
             "sektor": c["sektor"]}
    cli = cli or mitcad_cli()
    if yalniz_betik:
        return sonuc
    if not cli:
        sonuc["durum"] = "mitcad_cli_yok"
        sonuc["mesaj"] = ("mitcad-cli bulunamadı: RRS_MITCAD_CLI ortam değişkenini verin ya da MitCad'i derleyin "
                          "(bilesenler/mitcad/OKUBENI_MIHAD.md). Betik yazıldı; elle: mitcad-cli run mitcad_cizim.json "
                          "--save tasarim.mitcad --query mitcad_sorgu.json mitcad_yuzler.json")
        return sonuc
    tasarim = cd / "tasarim.mitcad"
    r = _calistir(cli, cd / "mitcad_cizim.json", cd, ["--save", str(tasarim), "--query", str(cd / "mitcad_sorgu.json"),
                                                       str(cd / "mitcad_yuzler.json")])
    (cd / "mitcad_cizim.log").write_text(r.stdout + "\n" + r.stderr, encoding="utf-8")
    if r.returncode != 0 or not (cd / "mitcad_yuzler.json").is_file():
        sonuc.update(durum="mitcad_hata", kod=r.returncode, gunluk=str(cd / "mitcad_cizim.log"))
        return sonuc
    cevap = json.loads((cd / "mitcad_yuzler.json").read_text(encoding="utf-8"))
    yuzler = cevap if isinstance(cevap, list) else cevap.get("faces", [])
    yamalar = yuzleri_siniflandir(yuzler, c["istasyonlar"], c["sektor"])
    step = cd / "cfd_akis.step"
    (cd / "mitcad_yuzler_betik.json").write_text(json.dumps(yuz_betigi(c["govdeler"]["cfd"], yamalar, step), indent=1),
                                                 encoding="utf-8")
    r2 = _calistir(cli, cd / "mitcad_yuzler_betik.json", cd, ["--open", str(tasarim), "--save", str(tasarim)])
    (cd / "mitcad_yuzler.log").write_text(r2.stdout + "\n" + r2.stderr, encoding="utf-8")
    if r2.returncode != 0 or not step.is_file():
        sonuc.update(durum="mitcad_hata", kod=r2.returncode, gunluk=str(cd / "mitcad_yuzler.log"))
        return sonuc
    sonuc.update(durum="tamam", tasarim=str(tasarim), cfd_step=str(step), donanim_step=str(cd / "swirler_donanim.step"),
                 yamalar={k: len(v) for k, v in yamalar.items()})
    (cd / "yamalar.json").write_text(json.dumps(yamalar, indent=1), encoding="utf-8")
    return sonuc
