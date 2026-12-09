#!/usr/bin/env python3
"""Kabul (acceptance) test geometrileri ve cfg dosyaları üretici  (python gmsh, OCC çekirdeği, mm birim).

Kullanım:
    python3 tools/kabul_geometrileri.py [--cikti run/accept] [--backend polyMesher_ref] [vaka ...]

Vaka adları verilirse yalnız o vakaların STEP/cfg dosyaları yazılır ve manifestte yalnız o kayıtlar değiştirilir / eklenir
(örn. ``cad_dikis cad_dikis_bl_yok cad_dikis_dar``).

Her geometri için ``run/accept/<geo>.step`` yazılır; her test için bir veya birden çok cfg:

    <test>.cfg          MEVCUT sözdizimi   (layers n N growth r transition t | firstHeight h patches ...)
    <test>_first.cfg    mevcut sözdizimi + 'layerMethod first'      (yeni BL-önce akışı; eski backend reddeder)
    <test>_ar.cfg       'layers n 3 growth 1.2 aspectRatio 5.294117647058823 patches ...' + 'layerMethod first'

Ayrıca ``run/accept/kabul_listesi.json`` (manifest) yazılır: her testin cfg'si, geometrisi, türü, istenen BL
profili (ideal h_i, T), yama -> CAD yüzeyi geometrik yüklemi (patch etiketinin doğru yüzeyde olduğunu denetlemek
için), analitik CAD hacmi, dar aralık bilgisi ve birim eşdeğerliği eşleri.  ``tools/kabul_testi.py`` bu
manifesti okur.

Yüz kimlikleri (cfg 'faces' listeleri) sabit yazılmaz: STEP dosyası Gmsh/OCC ile yeniden içe aktarılır (polyMesher
ile aynı içe aktarma), her CAD yüzü için yüzey üzerindeki bir nokta (ağırlık merkezine en yakın yüzey noktası)
yamanın geometrik yüklemiyle sınıflandırılır.  Backend ikilisi varsa ``--list`` çıktısındaki alanlarla çapraz
kontrol edilir.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

A1_REF = 5.294117647058823  # referans smooth-transition_1 / aspect-ratio etkin A_1 (BL_SARTNAME 11.2)


# ------------------------------------------------------------------------------------------ yüzey yüklemleri
def plane(p, n):
    """Düzlem: nokta p, normal n (normalize edilir)."""
    L = math.sqrt(sum(c * c for c in n))
    return {"tur": "duzlem", "nokta": list(map(float, p)), "normal": [c / L for c in n]}


def cylinder(p, axis, r):
    L = math.sqrt(sum(c * c for c in axis))
    return {"tur": "silindir", "nokta": list(map(float, p)), "eksen": [c / L for c in axis], "yaricap": float(r)}


def surf_distance(s, x):
    """Noktanın yüzeye (sonsuz düzlem / sonsuz silindir) uzaklığı."""
    p = s["nokta"]
    d = [x[i] - p[i] for i in range(3)]
    if s["tur"] == "duzlem":
        return abs(sum(d[i] * s["normal"][i] for i in range(3)))
    a = s["eksen"]
    t = sum(d[i] * a[i] for i in range(3))
    rad = [d[i] - t * a[i] for i in range(3)]
    return abs(math.sqrt(sum(c * c for c in rad)) - s["yaricap"])


def ideal_profile(h1, r, n):
    h = [h1 * r ** i for i in range(n)]
    T = h1 * n if abs(r - 1) < 1e-12 else h1 * (r ** n - 1) / (r - 1)
    return h, T


# ------------------------------------------------------------------------------------------ geometri kurucular
def _occ():
    import gmsh
    return gmsh.model.occ


def g_kutu(s=1.0):
    occ = _occ()
    return occ.addBox(0, 0, 0, 40 * s, 20 * s, 20 * s)


def g_boru():
    return _occ().addCylinder(0, 0, 0, 40, 0, 0, 5)


def g_aralik(gap):
    return _occ().addBox(0, 0, 0, 16, 8, gap)


def _prism_xz(poly_xz, ly):
    """x-z düzlemindeki çokgeni y yönünde ly kadar ötele (katı)."""
    occ = _occ()
    pts = [occ.addPoint(x, 0, z) for x, z in poly_xz]
    lines = [occ.addLine(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    loop = occ.addCurveLoop(lines)
    surf = occ.addPlaneSurface([loop])
    out = occ.extrude([(2, surf)], 0, ly, 0)
    return [t for d, t in out if d == 3][0]


def g_kama_aralik(g0, g1, L=20.0, ly=8.0):
    return _prism_xz([(0, 0), (L, 0), (L, g1), (0, g0)], ly)


def g_keskin_kama(angle_deg=10.0, L=25.0, ly=8.0):
    return _prism_xz([(0, 0), (L, 0), (0, L * math.tan(math.radians(angle_deg)))], ly)


def g_l_kanal():
    occ = _occ()
    a = occ.addBox(0, 0, 0, 30, 10, 10)
    b = occ.addBox(20, 0, 0, 10, 30, 10)
    out, _ = occ.fuse([(3, a)], [(3, b)])
    v = [t for d, t in out if d == 3]
    assert len(v) == 1
    occ.synchronize()
    occ.removeAllDuplicates()
    return v[0]


def g_basamak():
    occ = _occ()
    a = occ.addBox(0, 0, 0, 40, 10, 10)
    b = occ.addBox(0, 0, 0, 15, 10, 4)
    out, _ = occ.cut([(3, a)], [(3, b)])
    return [t for d, t in out if d == 3][0]


def g_ince_plaka():
    occ = _occ()
    a = occ.addBox(0, 0, 0, 30, 10, 10)
    b = occ.addBox(14.8, 0, 0, 0.4, 10, 6)
    out, _ = occ.cut([(3, a)], [(3, b)])
    return [t for d, t in out if d == 3][0]


def g_cad_dikis(serit=0.5, pim_r=3.0):
    """cad_dikis (F3): CAD yüz sınırının featureAngle ALTINDA kaldığı dikişler tek `walls` yamasında.

    x-z profili y'de 10 mm ötelenir (50 x 10 x 10).  Alt duvar profili (kırık = ardışık parçalar arası açı):
      x 0-8 düz | teğet dikiş (0°) | x 8..8+serit dar şerit yüz (0.5 mm; 0.3 mm: cad_dikis_dar) | teğet dikiş (0°) | düz -> 20° | 12° | 8° | 35° | 35° | düz
      | R = 6 mm silindir yay (25° dönüş, 0° ve 25° teğet dikiş: eğri yüz) -> 25° eğik düz parça -> çıkış (x = 50).
    Üst duvar (z = 10) düz tek yüzdür; üzerine occ.fragment ile sivri uçlu şerit yüz (taban 0.6 mm, boy 12 mm, tepe ~2.9°)
    oyulur (eş düzlemli, 0° dikiş; ucu iğne üçgen üretir).  Üst duvardan `pim_r` yarıçaplı, 3 mm boylu bir silindir
    sarkıtılır (kendi dikişi olan TEK tam silindir yüz; kapak ve kök kenarı 90°, gerçek özellik).
    Tüm duvar yüzleri `walls` yamasında; giriş x = 0, çıkış x = 50 düzlemleridir.
    """
    occ = _occ()
    tn = lambda a: math.tan(math.radians(a))
    z1 = 6 * tn(20)
    z2 = z1 + 6 * tn(8)
    z3 = z2
    z4 = z3 - 4 * tn(35)
    xs, rr, phi = 42.0, 6.0, math.radians(25)
    pl = [(0, 0), (8, 0), (8 + serit, 0), (14, 0), (20, z1), (26, z2), (32, z3), (36, z4), (xs, z4)]
    pp = [occ.addPoint(x, 0, z) for x, z in pl]
    pa = occ.addPoint(xs + rr * math.sin(phi), 0, z4 + rr * (1 - math.cos(phi)))   # yayın sonu
    pc = occ.addPoint(xs, 0, z4 + rr)                                                # yay merkezi
    pb = occ.addPoint(50, 0, z4 + rr * (1 - math.cos(phi)) + (50 - xs - rr * math.sin(phi)) * math.tan(phi))
    pt = [occ.addPoint(50, 0, 10), occ.addPoint(0, 0, 10)]
    ln = [occ.addLine(pp[i], pp[i + 1]) for i in range(len(pp) - 1)]
    ln += [occ.addCircleArc(pp[-1], pc, pa), occ.addLine(pa, pb), occ.addLine(pb, pt[0]), occ.addLine(pt[0], pt[1]),
           occ.addLine(pt[1], pp[0])]
    surf = occ.addPlaneSurface([occ.addCurveLoop(ln)])
    vol = [t for d, t in occ.extrude([(2, surf)], 0, 10, 0) if d == 3][0]
    pin = occ.addCylinder(30, 5, 10, 0, 0, -3, pim_r)
    out, _ = occ.cut([(3, vol)], [(3, pin)])
    vol = [t for d, t in out if d == 3][0]
    q = [occ.addPoint(2, 5 - 0.3, 10), occ.addPoint(2, 5 + 0.3, 10), occ.addPoint(14, 5, 10)]
    tri = occ.addPlaneSurface([occ.addCurveLoop([occ.addLine(q[i], q[(i + 1) % 3]) for i in range(3)])])
    occ.fragment([(3, vol)], [(2, tri)])
    return vol


# ------------------------------------------------------------------------------------------ vaka tanımları
H1 = 0.2      # firstHeight modunda ilk yükseklik [mm]
N, R = 3, 1.2
_, T_REQ = ideal_profile(H1, R, N)  # 0.728 mm


def _box_patches(L, W, H, bl_walls):
    """40x20x20 kutu: giriş x=0, çıkış x=L; duvarlar alt (z=0), ust (z=H), yan1 (y=0), yan2 (y=W)."""
    walls = {"alt_duvar": plane((0, 0, 0), (0, 0, 1)), "ust_duvar": plane((0, 0, H), (0, 0, 1)),
             "yan_duvar1": plane((0, 0, 0), (0, 1, 0)), "yan_duvar2": plane((0, W, 0), (0, 1, 0))}
    P = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
         "outlet": {"tip": "outlet", "yuzeyler": [plane((L, 0, 0), (1, 0, 0))]}}
    if bl_walls == "tek":
        P["alt_duvar"] = {"tip": "wall", "yuzeyler": [walls["alt_duvar"]]}
        P["diger_duvar"] = {"tip": "wall", "yuzeyler": [walls[k] for k in ("ust_duvar", "yan_duvar1", "yan_duvar2")]}
    else:
        P["duvar"] = {"tip": "wall", "yuzeyler": list(walls.values())}
    return P


def cases():
    """Geometri ve test tanımları.  Her test: ad, geometri, yamalar, BL, boyutlar, beklenti."""
    C = []
    tr = {"mod": "transition", "n": N, "r": R, "transition": 0.272}
    fh = {"mod": "firstHeight", "n": N, "r": R, "h1": H1}
    # (a) kutu
    geo = {"ad": "kutu", "kur": lambda: g_kutu(), "hacim": 40 * 20 * 20.0}
    sz = {"minSize": 0.5, "maxSize": 2.0}
    C.append(dict(ad="kutu_tek_duvar", geo=geo, yamalar=_box_patches(40, 20, 20, "tek"), bl=dict(fh, duvarlar=["alt_duvar"]),
                  boy=sz, tur="duz_plaka",
                  aciklama="Düz plaka: BL yalnız alt duvarda (z=0), firstHeight 0.2 mm, N=3, r=1.2 -> ideal profil"))
    C.append(dict(ad="kutu_tek_duvar_tr", geo=geo, yamalar=_box_patches(40, 20, 20, "tek"), bl=dict(tr, duvarlar=["alt_duvar"]),
                  boy=sz, tur="duz_plaka_tr", aciklama="Düz plaka, smooth-transition (transition 0.272) modu"))
    C.append(dict(ad="kutu_tum_duvar", geo=geo, yamalar=_box_patches(40, 20, 20, "tum"), bl=dict(fh, duvarlar=["duvar"]),
                  boy=sz, tur="duz_plaka_kose",
                  aciklama="Kutu: BL dört yan duvarda (içbükey 90° kenarlar), firstHeight 0.2 mm"))
    C.append(dict(ad="kutu_bl_yok", geo=geo, yamalar=_box_patches(40, 20, 20, "tum"), bl=None, boy=sz, tur="bl_yok",
                  aciklama="Kutu, BL kapalı: yalnız tet->poly çekirdek"))
    # birim eşdeğeri: aynı kutu 1/10 ölçekli sayılarla (cm), scale 0.01, uzunluk parametreleri /10
    geo_cm = {"ad": "kutu_cm", "kur": lambda: g_kutu(0.1), "hacim": 4 * 2 * 2.0}
    fh_cm = dict(fh, h1=H1 / 10)
    C.append(dict(ad="kutu_tek_duvar_cm", geo=geo_cm, yamalar=_scale_patches(_box_patches(40, 20, 20, "tek"), 0.1),
                  bl=dict(fh_cm, duvarlar=["alt_duvar"]), boy={"minSize": 0.05, "maxSize": 0.2}, olcek=0.01,
                  tur="duz_plaka", birim_esi="kutu_tek_duvar", birim_carpani=10.0,
                  aciklama="kutu_tek_duvar ile aynı fiziksel geometri: koordinatlar cm sayısıyla, scale 0.01"))
    # (b) boru
    geo = {"ad": "boru", "kur": g_boru, "hacim": math.pi * 25 * 40}
    yb = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
          "outlet": {"tip": "outlet", "yuzeyler": [plane((40, 0, 0), (1, 0, 0))]},
          "boru_duvar": {"tip": "wall", "yuzeyler": [cylinder((0, 0, 0), (1, 0, 0), 5)]}}
    C.append(dict(ad="boru", geo=geo, yamalar=yb, bl=dict(fh, h1=0.1, duvarlar=["boru_duvar"]),
                  boy={"minSize": 0.3, "maxSize": 1.2}, tur="egri_duvar",
                  aciklama="Silindirik boru (r=5 mm): eğri duvarda yol / normal izdüşüm ayrımı, firstHeight 0.1 mm"))
    C.append(dict(ad="boru_bl_yok", geo=geo, yamalar=yb, bl=None, boy={"minSize": 0.3, "maxSize": 1.2}, tur="bl_yok",
                  aciklama="Boru, BL kapalı"))
    # (c) kutu + silindir (ürünün 'kutu' örneği; STEP kopyalanır)
    geo = {"ad": "kutu_silindir", "kopya": os.path.join(ROOT, "run", "kutu_silindir.step"),
           "hacim": 40 * 20 * 20 - math.pi * 16 * 20}
    yk = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
          "outlet": {"tip": "outlet", "yuzeyler": [plane((40, 0, 0), (1, 0, 0))]},
          "walls": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (0, 0, 1)), plane((0, 0, 20), (0, 0, 1)),
                                                 plane((0, 0, 0), (0, 1, 0)), plane((0, 20, 0), (0, 1, 0)),
                                                 cylinder((10, 10, 0), (0, 0, 1), 4)]}}
    C.append(dict(ad="kutu_silindir", geo=geo, yamalar=yk, bl=dict(tr, duvarlar=["walls"]), boy={}, tur="genel",
                  aciklama="Ürünün kutu örneği (run/kutu.cfg) + giriş/çıkış ayrımı; smooth-transition 0.272"))
    C.append(dict(ad="kutu_silindir_bl_yok", geo=geo, yamalar=yk, bl=None, boy={}, tur="bl_yok",
                  aciklama="Kutu + silindir, BL kapalı"))
    # (d) dar aralık: iki paralel duvar, aralık = 1x, 2x, 4x istenen toplam T (0.728 mm)
    for k in (1, 2, 4):
        g = k * T_REQ
        geo = {"ad": f"aralik_{k}x", "kur": (lambda g=g: g_aralik(g)), "hacim": 16 * 8 * g}
        ya = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
              "outlet": {"tip": "outlet", "yuzeyler": [plane((16, 0, 0), (1, 0, 0))]},
              "alt_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (0, 0, 1))]},
              "ust_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, g), (0, 0, 1))]},
              "yan_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (0, 1, 0)), plane((0, 8, 0), (0, 1, 0))]}}
        C.append(dict(ad=f"aralik_{k}x", geo=geo, yamalar=ya, bl=dict(fh, duvarlar=["alt_duvar", "ust_duvar"]),
                      boy={"minSize": min(0.25, g / 2), "maxSize": 0.8}, tur="dar_aralik",
                      aralik={"duvar_a": "alt_duvar", "duvar_b": "ust_duvar", "g": g, "yon": [0, 0, 1], "kat": k},
                      aciklama=f"Paralel duvarlar, aralık {g:.3f} mm = {k} x T_istenen ({T_REQ:.3f} mm); iki duvarda BL"))
    # yakınsayan aralık (kama): 4T -> 0.5T
    g0, g1 = 4 * T_REQ, 0.5 * T_REQ
    geo = {"ad": "kama_aralik", "kur": lambda: g_kama_aralik(g0, g1), "hacim": 0.5 * (g0 + g1) * 20 * 8}
    # üst eğik düzlem z = g0 - (g0-g1) x / 20  ->  normal ((g0-g1)/20, 0, 1)
    yk2 = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
           "outlet": {"tip": "outlet", "yuzeyler": [plane((20, 0, 0), (1, 0, 0))]},
           "alt_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (0, 0, 1))]},
           "ust_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, g0), ((g0 - g1) / 20.0, 0, 1))]},
           "yan_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (0, 1, 0)), plane((0, 8, 0), (0, 1, 0))]}}
    C.append(dict(ad="kama_aralik", geo=geo, yamalar=yk2, bl=dict(fh, duvarlar=["alt_duvar", "ust_duvar"]),
                  boy={"minSize": 0.15, "maxSize": 0.8}, tur="dar_aralik_kama",
                  aralik={"duvar_a": "alt_duvar", "duvar_b": "ust_duvar", "g0": g0, "g1": g1, "L": 20.0},
                  aciklama="Yakınsayan aralık: 4T (x=0) -> 0.5T (x=20); sıkıştırma / sonlandırma bölgesi"))
    # (e) içbükey köşe (L kanal) ve keskin dışbükey kenar (basamak, ince plaka)
    geo = {"ad": "l_kanal", "kur": g_l_kanal, "hacim": 30 * 10 * 10 + 10 * 20 * 10.0}
    yl = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
          "outlet": {"tip": "outlet", "yuzeyler": [plane((0, 30, 0), (0, 1, 0))]},
          "duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (0, 0, 1)), plane((0, 0, 10), (0, 0, 1)),
                                                 plane((0, 0, 0), (0, 1, 0)), plane((0, 10, 0), (0, 1, 0)),
                                                 plane((20, 0, 0), (1, 0, 0)), plane((30, 0, 0), (1, 0, 0))]}}
    C.append(dict(ad="l_kanal", geo=geo, yamalar=yl, bl=dict(fh, duvarlar=["duvar"]), boy={"minSize": 0.4, "maxSize": 1.5},
                  tur="kose", aciklama="L kanal: içbükey (90°) ve dışbükey (270°) dönüş kenarları, firstHeight 0.2"))
    C.append(dict(ad="l_kanal_bl_yok", geo=geo, yamalar=yl, bl=None, boy={"minSize": 0.4, "maxSize": 1.5}, tur="bl_yok",
                  aciklama="L kanal, BL kapalı"))
    geo = {"ad": "basamak", "kur": g_basamak, "hacim": 40 * 10 * 10 - 15 * 10 * 4.0}
    yb2 = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
           "outlet": {"tip": "outlet", "yuzeyler": [plane((40, 0, 0), (1, 0, 0))]},
           "duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (0, 0, 1)), plane((0, 0, 4), (0, 0, 1)),
                                                  plane((0, 0, 10), (0, 0, 1)), plane((0, 0, 0), (0, 1, 0)),
                                                  plane((0, 10, 0), (0, 1, 0)), plane((15, 0, 0), (1, 0, 0))]}}
    C.append(dict(ad="basamak", geo=geo, yamalar=yb2, bl=dict(fh, duvarlar=["duvar"]), boy={"minSize": 0.4, "maxSize": 1.5},
                  tur="kose", aciklama="Geriye bakan basamak: keskin dışbükey kenar (akışkan açısı 270°)"))
    geo = {"ad": "ince_plaka", "kur": g_ince_plaka, "hacim": 30 * 10 * 10 - 0.4 * 10 * 6.0}
    yp = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
          "outlet": {"tip": "outlet", "yuzeyler": [plane((30, 0, 0), (1, 0, 0))]},
          "kanal_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 10), (0, 0, 1)), plane((0, 0, 0), (0, 1, 0)),
                                                       plane((0, 10, 0), (0, 1, 0)), plane((0, 0, 0), (0, 0, 1))]},
          "plaka": {"tip": "wall", "yuzeyler": [plane((14.8, 0, 0), (1, 0, 0)), plane((15.2, 0, 0), (1, 0, 0)),
                                                 plane((0, 0, 6), (0, 0, 1))]}}
    C.append(dict(ad="ince_plaka", geo=geo, yamalar=yp, bl=dict(fh, duvarlar=["kanal_duvar", "plaka"]),
                  boy={"minSize": 0.15, "maxSize": 1.5}, tur="kose",
                  aciklama="İnce plaka (0.4 mm < 2T): bıçak ucu, karşıt normaller, iki keskin dışbükey kenar"))
    # (f) karşıt normal / ayrık fan: çok dar açılı kama (10°)
    geo = {"ad": "keskin_kama", "kur": lambda: g_keskin_kama(10.0), "hacim": 0.5 * 25 * 25 * math.tan(math.radians(10)) * 8}
    hz = 25 * math.tan(math.radians(10))
    yk3 = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (0, 1, 0))]},
           "outlet": {"tip": "outlet", "yuzeyler": [plane((0, 8, 0), (0, 1, 0))]},
           "alt_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (0, 0, 1))]},
           "ust_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, hz), (hz / 25.0, 0, 1))]},
           "arka_duvar": {"tip": "wall", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]}}
    C.append(dict(ad="keskin_kama", geo=geo, yamalar=yk3, bl=dict(fh, duvarlar=["alt_duvar", "ust_duvar"]),
                  boy={"minSize": 0.15, "maxSize": 1.0}, tur="karsit_normal",
                  aciklama="10° kama: iki BL duvarı çok dar açıda birleşir (karşıt normaller, ayrık fan, sonlandırma)"))
    # (g) gen5 kesiti: CAD mikro kenarı + 'kapak' üçgeni (v33'te MESH INVALID; v33.1'den itibaren geçerli olmalı)
    geo = {"ad": "mikro_kose", "hazir": True, "hacim": None}
    ymk = {"farfield": {"tip": "patch", "yuzeyler": [plane((752, 0, 0), (1, 0, 0)), plane((738, 0, 0), (1, 0, 0)),
                                                       plane((0, 100, 0), (0, 1, 0)), plane((0, 86, 0), (0, 1, 0)),
                                                       plane((0, 0, 20), (0, 0, 1))]},
           "walls": {"tip": "wall", "yuzeyler": []}}   # kalan yüzler = üç B-spline yüz (analitik yüklem yok)
    ek_mk = ["growthRate 1.2", "curvatureAngle 18", "faceSizing local", "faceSizeRatio 1.5", "featureAngle 40",
             "narrowFaceCells 1", "faceSize walls 5"]
    kapak = {"yuzey_boyutu_mm": 5.0, "v33_kapak": 1, "v33_igne": 8, "v33_mikro_kenar": 4,
             "yer_mm": [745.077, 94.86, 3.59], "gecerli_baslangic": "v33.1",
             "aciklama": "faceSize walls 5: yüz düğümü ~0.25 um kenara oturan uzun segmentin ortasında; "
                         "kapak bandı faceSize 4.5-6.0 (4.75, 5.25, 5.75 doğrulandı)"}
    C.append(dict(ad="mikro_kose", geo=geo, yamalar=ymk, bl=dict(tr, duvarlar=["walls"]),
                  boy={"minSize": 1, "maxSize": 125}, ek=ek_mk, tur="kapak_ucgeni", v331=True, kapak=kapak,
                  aciklama="gen5 kesiti: teğet-sürekli iki B-spline yüzün dikişi keskin kenara 1e-3 mm mikro eğriyle ulaşır "
                           "-> yüzey ağında kapak üçgeni (v33: MESH INVALID)"))
    C.append(dict(ad="mikro_kose_bl_yok", geo=geo, yamalar=ymk, bl=None, boy={"minSize": 1, "maxSize": 125}, ek=ek_mk,
                  tur="kapak_ucgeni", v331=True, kapak=kapak,
                  aciklama="mikro_kose, BL kapalı: kapak yalnız yüzey -> çekirdek dual yolunda sınanır (< 1 s)"))
    # (h) CAD yüz sınırı featureAngle'in altında kalan dikişler (F3; v33.1 duvar çokgenini eğriden geçirir; v33.2 kuralı)
    ek_cd = ["growthRate 1.2", "curvatureAngle 18", "faceSizing local", "faceSizeRatio 1.5", "featureAngle 40",
             "narrowFaceCells 1", "faceSize walls 0.8"]
    ycd = {"inlet": {"tip": "inlet", "yuzeyler": [plane((0, 0, 0), (1, 0, 0))]},
           "outlet": {"tip": "outlet", "yuzeyler": [plane((50, 0, 0), (1, 0, 0))]},
           "walls": {"tip": "wall", "yuzeyler": []}}   # kalan yüzler = tek `walls` yaması (bütün dikişler aynı yamada)
    # beklentiler: ölçüm /home/claude/feat/arac/feat_ihlal.py (geçici sürüm; F4 aracı tools/feat_ihlal.py gelince sayılar
    # yeniden doğrulanır).  'keskin' 9: 90° düz kenar köşeleri / pim kenarı, v33.1 ve prototipte aynı (ölçüm tabanı).
    def ozellik(v331_toplam, v331_ys, bl, dar=False):
        return {"arac": "feat_ihlal.py", "cad_olcek_carpani": 1000.0, "yama": "walls", "featureAngle": 40,
                "olculen": {"v331": {"toplam": v331_toplam, "yumusak_teget": v331_ys},
                            "prototip": {"komut": "PM_FEAT_CAD=0 PM_FEAT_GUARD=0.25 pm_arch2",
                                         "yumusak_teget": 35 if dar else (4 if bl else v331_ys), "igne_korumasi": 11 if bl else 0}},
                "beklenen": {"v331": {"yumusak_teget_en_az": 100},
                             "v332": {"yumusak_teget_en_cok": 35 if dar else 4, "asan_diger": 0,
                                      "igne_korumasi_en_az": 1, "keskin_taban_en_cok": 11 if dar else 9}},
                "dikis_acilari_derece": [0, 8, 12, 20, 35], "dar_serit_mm": 0.3 if dar else 0.5,
                "sivri_uc": "ust duvar, taban 0.6 mm, boy 12 mm", "tek_yuz_dikisi": "pim (silindir, 3 mm yaricap)",
                "sure_s_en_cok": 10}
    geo = {"ad": "cad_dikis", "kur": lambda: g_cad_dikis(0.5), "hacim": None}
    ac = ("x-z profili ötelenmiş 50x10x10 kanal; tek walls yamasında yumuşak kırıklar (8/12/20/35°), eş düzlemli teğet dikişler "
          "(0°), teğet R=6 yay + eğik düz, 0.5 mm dar şerit, sivri uçlu üst şerit (iğne), 3 mm'lik tam silindir pim (kendi dikişi)")
    C.append(dict(ad="cad_dikis", geo=geo, yamalar=ycd, bl=dict(tr, duvarlar=["walls"]), boy={"minSize": 0.2, "maxSize": 1.0},
                  ek=ek_cd, tur="cad_dikis", v332=True, ozellik=ozellik(157, 148, True), hacim_bagil_tol=5e-3,
                  aciklama="CAD dikişi özellik değil (v33.1): " + ac))
    C.append(dict(ad="cad_dikis_bl_yok", geo=geo, yamalar=ycd, bl=None, boy={"minSize": 0.2, "maxSize": 1.0}, ek=ek_cd,
                  tur="cad_dikis", v332=True, ozellik=ozellik(158, 149, False), hacim_bagil_tol=5e-3,
                  aciklama="cad_dikis, BL kapalı (katmansız yol: tet sınır üçgenlerinden karar)"))
    geo = {"ad": "cad_dikis_dar", "kur": lambda: g_cad_dikis(0.3), "hacim": None}
    C.append(dict(ad="cad_dikis_dar", geo=geo, yamalar=ycd, bl=dict(tr, duvarlar=["walls"]), boy={"minSize": 0.2, "maxSize": 1.0},
                  ek=ek_cd, tur="cad_dikis", v332=True, ozellik=ozellik(213, 202, True, dar=True), hacim_bagil_tol=5e-3,
                  aciklama="cad_dikis, ama 0.3 mm dar şerit (h = 0.8 mm'nin çok altında; prototipte de çözülmeyen sınır vakası): " + ac))
    return C


def _scale_patches(P, s):
    out = {}
    for k, v in P.items():
        ys = []
        for y in v["yuzeyler"]:
            y = dict(y)
            y["nokta"] = [c * s for c in y["nokta"]]
            if "yaricap" in y:
                y["yaricap"] *= s
            ys.append(y)
        out[k] = dict(v, yuzeyler=ys)
    return out


# ------------------------------------------------------------------------------------------ STEP + yüz sınıflandırma
def write_step(geo, outdir):
    import gmsh
    path = os.path.join(outdir, geo["ad"] + ".step")
    if geo.get("hazir"):  # depoda hazır duran STEP (örn. gen5 kesiti: tools/mikro_kose_kes.py); yeniden yazılmaz
        if not os.path.isfile(path):
            raise RuntimeError(f"{path} yok (hazır STEP; tools/mikro_kose_kes.py ile üretilir)")
        return path
    if "kopya" in geo:
        import shutil
        shutil.copyfile(geo["kopya"], path)
        return path
    gmsh.clear()
    gmsh.model.add(geo["ad"])
    geo["kur"]()
    gmsh.model.occ.synchronize()
    gmsh.write(path)
    return path


def classify_faces(step_path, patches, tol=1e-6):
    """STEP'i yeniden içe aktar; her CAD yüzünü yüklemlere göre bir yamaya ata.  {yama: [yüz id]} ve yüz listesi."""
    import gmsh
    gmsh.clear()
    gmsh.model.add("chk")
    gmsh.model.occ.importShapes(step_path)
    gmsh.model.occ.synchronize()
    x0, y0, z0, x1, y1, z1 = gmsh.model.getBoundingBox(-1, -1)
    diag = math.dist((x0, y0, z0), (x1, y1, z1))
    res = {k: [] for k in patches}
    faces = []
    for _, tag in gmsh.model.getEntities(2):
        com = gmsh.model.occ.getCenterOfMass(2, tag)
        # yüzey üzerinde, merkeze en yakın nokta + yüzün parametre ortası (iki örnek)
        # yüzey üzerinde örnek noktalar: merkeze en yakın yüzey noktası + parametre uzayında 4x4 ızgara
        # (kırpılmış düzlemde ızgara noktası yüzün dışına düşebilir ama aynı yüzey üzerindedir)
        pts = [gmsh.model.getClosestPoint(2, tag, com)[0]]
        b = gmsh.model.getParametrizationBounds(2, tag)
        for fu in (0.1, 0.37, 0.63, 0.9):
            for fv in (0.1, 0.37, 0.63, 0.9):
                pts.append(gmsh.model.getValue(2, tag, [b[0][0] + fu * (b[1][0] - b[0][0]),
                                                        b[0][1] + fv * (b[1][1] - b[0][1])]))
        area = gmsh.model.occ.getMass(2, tag)
        hit = []
        for name, P in patches.items():
            if any(all(surf_distance(s, p) < tol * diag for p in pts) for s in P["yuzeyler"]):
                hit.append(name)
        if not hit:  # yükleme uymayan yüz: tek bir "kalan" yama (yuzeyler = []) varsa ona (örn. B-spline duvarlar)
            hit = [name for name, P in patches.items() if not P["yuzeyler"]]
        if len(hit) != 1:
            raise RuntimeError(f"{os.path.basename(step_path)}: yüz {tag} (merkez {com}) yama eşleşmesi belirsiz: {hit}")
        res[hit[0]].append(tag)
        faces.append({"id": tag, "alan": area, "merkez": list(com), "yama": hit[0]})
    vols = gmsh.model.getEntities(3)
    vol = sum(gmsh.model.occ.getMass(3, t) for _, t in vols)
    for k, v in res.items():
        if not v:
            raise RuntimeError(f"{os.path.basename(step_path)}: yama {k} hiçbir CAD yüzüyle eşleşmedi")
    return res, faces, vol


def crosscheck_list(backend, step_path, faces):
    """polyMesher --list çıktısı ile yüz kimlik / alan çapraz kontrolü (ikili varsa)."""
    if not backend or not os.path.isfile(backend):
        return "backend yok: çapraz kontrol atlandı"
    out = subprocess.run([backend, "--list", step_path], capture_output=True, text=True, timeout=120).stdout
    lst = {}
    for line in out.splitlines():
        m = re.match(r"\s+(\d+)\s+(.+?)\s+([-+0-9.eE]+)\s+\(", line)  # tür iki sözcük olabilir (BSpline surface)
        if m:
            lst[int(m.group(1))] = float(m.group(3))
    for f in faces:
        a = lst.get(f["id"])
        if a is None or abs(a - f["alan"]) > 1e-3 * max(1e-9, abs(a)):
            raise RuntimeError(f"--list çapraz kontrolü başarısız: yüz {f['id']} alan {f['alan']} / --list {a}")
    return f"--list ile {len(faces)} yüz eşleşti"


# ------------------------------------------------------------------------------------------ cfg yazımı
def layers_line(bl, variant, scale_len=1.0):
    pats = " ".join(bl["duvarlar"])
    if variant == "ar":
        return f"layers n {bl['n']} growth {bl['r']:g} aspectRatio {A1_REF!r} patches {pats}"
    if bl["mod"] == "firstHeight":
        return f"layers n {bl['n']} growth {bl['r']:g} firstHeight {bl['h1']:g} patches {pats}"
    return f"layers n {bl['n']} growth {bl['r']:g} transition {bl['transition']:g} patches {pats}"


def cfg_text(case, face_ids, variant):
    L = [f"# kabul testi {case['ad']} ({variant}) -- tools/kabul_geometrileri.py tarafından üretildi; elle düzenlemeyin",
         f"# {case['aciklama']}",
         f"geometry {case['geo']['ad']}.step",
         f"scale {case.get('olcek', 0.001):g}"]
    for k in ("minSize", "maxSize"):
        if k in case["boy"]:
            L.append(f"{k} {case['boy'][k]:g}")
    for name, P in case["yamalar"].items():
        L.append(f"patch {name} type {P['tip']} faces " + " ".join(map(str, sorted(face_ids[name]))))
    L.extend(case.get("ek", []))
    if variant in ("first", "ar"):
        L.append("layerMethod first")
    if case["bl"]:
        L.append(layers_line(case["bl"], variant))
    L.append(f"output openfoam {case['ad']}Case")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cikti", default=os.path.join(ROOT, "run", "accept"))
    ap.add_argument("--backend", default=os.path.join(ROOT, "polyMesher_ref"),
                    help="--list çapraz kontrolü için ikili (yoksa atlanır)")
    ap.add_argument("vaka", nargs="*")
    a = ap.parse_args(argv)
    import gmsh
    os.makedirs(a.cikti, exist_ok=True)
    gmsh.initialize(["-noenv"])
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setNumber("General.Verbosity", 1)
    manifest = {"surum": 1, "birim": "mm (CAD koordinatları; 'scale' ile metreye çevrilir)",
                "aciklama": "tools/kabul_geometrileri.py çıktısı; tools/kabul_testi.py okur",
                "A1_referans": A1_REF, "testler": []}
    mpath = os.path.join(a.cikti, "kabul_listesi.json")
    done_geo = {}
    for case in cases():
        if a.vaka and case["ad"] not in a.vaka:
            continue
        g = case["geo"]
        if g["ad"] not in done_geo:
            step = write_step(g, a.cikti)
            done_geo[g["ad"]] = step
        step = done_geo[g["ad"]]
        ids, faces, vol = classify_faces(step, case["yamalar"])
        cc = crosscheck_list(a.backend, step, faces)
        if g["hacim"] is None:  # analitik değer yok (B-spline kesit): OCC hacmi
            g["hacim"] = vol
        variants = ["mevcut", "first"] + (["ar"] if case["bl"] else [])
        files = {}
        for v in variants:
            fn = case["ad"] + ("" if v == "mevcut" else "_" + v) + ".cfg"
            with open(os.path.join(a.cikti, fn), "w", newline="\n") as f:
                f.write(cfg_text(case, ids, v))
            files[v] = fn
        bl = None
        if case["bl"]:
            bl = dict(case["bl"])
            if bl["mod"] == "firstHeight":
                h, T = ideal_profile(bl["h1"], bl["r"], bl["n"])
                bl["ideal_h"] = h
                bl["ideal_T"] = T
        rec = {"ad": case["ad"], "tur": case["tur"], "aciklama": case["aciklama"], "geometri": g["ad"] + ".step",
               "cfg": files, "olcek": case.get("olcek", 0.001), "bl": bl,
               "bl_ar": ({"n": 3, "r": 1.2, "A1": A1_REF, "duvarlar": case["bl"]["duvarlar"]} if case["bl"] else None),
               "cad_hacim_analitik": g["hacim"], "cad_hacim_occ": vol,
               "yamalar": case["yamalar"], "yuz_kimlikleri": {k: sorted(v) for k, v in ids.items()},
               "list_capraz_kontrol": cc}
        for k in ("aralik", "birim_esi", "birim_carpani", "kapak", "v331", "v332", "ozellik", "hacim_bagil_tol"):
            if k in case:
                rec[k] = case[k]
        manifest["testler"].append(rec)
        print(f"{case['ad']:22s} {g['ad'] + '.step':22s} V={vol:10.3f} (analitik {g['hacim']:.3f})  "
              f"{', '.join(files.values())}  [{cc}]")
    gmsh.finalize()
    if a.vaka and os.path.isfile(mpath):
        # seçili vakalar: mevcut manifestte aynı adlı kayıtlar yerinde değiştirilir, yeniler sona eklenir (diğer kayıtlar
        # ve STEP / cfg dosyaları dokunulmaz; tam yeniden üretim STEP zaman damgası yüzünden bayt eşit değildir)
        eski = json.load(open(mpath, encoding="utf-8"))
        yeni = {t["ad"]: t for t in manifest["testler"]}
        eski["testler"] = [yeni.pop(t["ad"], t) for t in eski["testler"]] + list(yeni.values())
        manifest = eski
    if not a.vaka or os.path.isfile(mpath):
        with open(mpath, "w", newline="\n") as f:
            json.dump(manifest, f, indent=1, ensure_ascii=False)
        print("manifest:", mpath)
    return 0


if __name__ == "__main__":
    sys.exit(main())
