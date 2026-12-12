#!/usr/bin/env python3
"""OSCAR Private regresyon testi (L1-L4 laminer/ısıl vakalar + T1b/T2 türbülanslı kanal; isteğe bağlı T3b çatal).

Kullanım:
    python3 -B tests/regresyon.py <cozucu_yolu> [calisma_dizini] [--hizli] [--referans-olustur [--zorla]]
    python3 -B tests/regresyon.py <cozucu_yolu> [calisma_dizini] --catal <polyMesh_dizini>
                                  [--catal-noktalar 1500:2000:50] [--is N]

  cozucu_yolu     derlenmiş oscar_private (veya .exe)
  calisma_dizini  vakaların kopyalanıp koşulduğu dizin (varsayılan $HOME/op_runs; OP/ DIŞINDA olmalı)
  --hizli         turb_channel_20 (~11 s, 600x20 SST) atlanır; GENEL sonuç yalnız laminer/ısıl vakalardan.
  --referans-olustur
                  vakalar koşulur, eski referans ile yeni summary arasında ALAN ALAN FARK RAPORU basılır;
                  referans yalnız aşağıdaki karşılaştırma kuralını geçerse (fiziksel alanlar değişmemiş,
                  iterasyon birebir, sayısal olmayan alanlar aynı, kalıntılar aynı mertebe) yenilenir.
                  Geçmeyen vakanın referansı YAZILMAZ ve KALDI sayılır (--zorla ile yine de yazılır).
                  Referansı hiç olmayan vaka için ilk referans yazılır.
  --catal D       Çatal SST vakası (T3b), regresyona GİRMEZ (2000 iterasyon x birkaç koşu, dakikalar-saat).
                  D = OpenFOAM polyMesh dizini. Ayrıntı: catal_t3b() belgesi.

Yapılanlar:
  1. tests/cases/{poiseuille,zigzag_poiseuille,cavity,conduction,heated_channel,turb_channel_20,
     turb_channel_20_standard}.json çalışma dizinine kopyalanıp koşulur. Ek olarak cavity.json'dan koşu anında
     128x128 türev vaka (cavity128), zigzag_poiseuille.json'dan 100x20 türev vaka (zigzag100) ve 30° döndürülmüş
     polyMesh türevleri (zigzag_rot30 200x40, zigzag_rot30_100 100x20) üretilip koşulur (bkz. KAVITE128, ZIKZAK100,
     DONDURULMUS).
  2. summary.json, tests/referans/<vaka>.json ile aşağıdaki KARŞILAŞTIRMA KURALI ile karşılaştırılır.
  3. numpy varsa L1-L4, T1b, T2 analitik/literatür ölçütleri hesaplanır (result.vtu / boundary.vtp, tests/vturead.py).
     numpy yoksa yalnız summary karşılaştırma kipi çalışır (ölçüt satırları 'ATLANDI', GENEL sonucu etkilemez).

KARŞILAŞTIRMA KURALI (mimar kararı, 2026-12-05; summary.json düzleştirilmiş alan yolları üzerinde):
  atlanan     elapsed_s.
  birebir     iterations (tamsayı, birebir eşit); tüm sayısal olmayan alanlar (status, converged, type, name,
              warnings, files ...) birebir; bir tarafta olup diğerinde olmayan alan = fark.
  mertebe     kalıntı ve dengesizlik alanları: residuals/*, *mass_imbalance*, *heat_imbalance*, *continuity*.
              Yalnız mertebe karşılaştırılır:  |log10 max(|a|,t) - log10 max(|b|,t)| <= 1,
              t = 1e-13 * grup ölçeği (yuvarlama gürültüsü tabanı; iki değer de t altındaysa eşit sayılır).
  fiziksel    geri kalan tüm sayısal alanlar:  |a-b| <= 1e-8 * max(|a|,|b|) + 1e-10 * ölçek(grup).
              Tabloda 'oran' = |a-b| / (sağ taraf) verilir; oran <= 1 geçer.
  Grup ölçekleri (referans summary'den; yoksa yeni summary'den; vaka dosyasından yedek):
    debi      mass_flow, inlet_mass_flow, mass_imbalance  -> |giriş debisi| (global/inlet_mass_flow);
              0 ise (kapalı kavite) rho * U_ref * en büyük yama alanı
    basınç    p_avg, p_inlet_avg, p_outlet_avg, pressure_drop -> |pressure_drop| (referans basınç farkı);
              yoksa/0 ise dinamik basınç 0.5 * rho * U_ref^2
    kuvvet    force[*]   -> en büyük |yama kuvveti bileşeni|; 0 ise basınç ölçeği * en büyük yama alanı
    hız       U_avg[*]   -> U_ref = en büyük |U_avg bileşeni| (0 ise 1)
    sıcaklık  T_avg_*    -> max(T aralığı, 1 K)
    ısı       heat_rate, heat_source_total, heat_imbalance -> en büyük |heat_rate|, |heat_source_total|
    y+        yplus_*    -> en büyük yplus_max
    alan      area, mesh/volume, mesh/min_volume -> en büyük yama alanı / ağ hacmi
    ağ        max_skewness -> 1, max_non_orthogonality_deg -> 90 derece
    sayaç     cells, faces, points (ağ ve yama) -> ölçek 0 (pratikte birebir)
    boyutsuz  residuals/*, mass_imbalance_rel, continuity -> 1
    diğer     bilinmeyen alan -> kendi büyüklüğü max(|a|,|b|) (yalnız bağıl)

Ölçütler ve eşikler (doğrulama planı):
  L1 Poiseuille     dp/dx bağıl hata (x 0.5-0.9)                                  <= 1e-2
                    profil en büyük sapma max|u-u_a|/u_max, gelişmiş bölgede
                    (0.5<x<0.9) en kötü sütun; u_max = 1.5 U_b                     <= 5e-3
  L1z Zikzak        zigzag_poiseuille: 200x40, mesh.zigzag = 25 derece (y-çizgileri x boyunca 2 hücre periyotlu
                    zikzak; y-yüzleri 25° non-ortogonal, x-yüzleri çarpık, çarpıklık 0.233)
                    dp/dx bağıl hata (x 0.5-0.9)                                  <= 2e-2
                    profil en büyük sapma (L1 ile aynı tanım)                     <= 5e-3
                    hata(200x40) / hata(100x20, zigzag100) (ağla azalmalı)        <  1
  L1r Döndürülmüş   zigzag_rot30 / zigzag_rot30_100 (İP-3z2): L1z ağları --check-mesh --write-mesh ile polyMesh
      zikzak        olarak yazılır, noktalar z ekseni çevresinde 30° döndürülür, vaka mesh.type=polyMesh ile koşulur
                    (polyMesh okuma yolu + eksenle hizalı olmayan çarpık ağ). Ölçütler hücre merkezleri ve U
                    -30° geri döndürülerek L1z ile aynı tanımla:
                    dp/dx bağıl hata (200x40)                                     <= 2e-2
                    profil en büyük sapma (200x40)                                <= 5e-3
                    hata(200x40) / hata(100x20)                                   <  1
  L2 Kavite Re=100  64²:  |u_min - ref|, |v_min - ref| (merkez hatları)            <= 2e-3
                    128²: sapma(128²) / sapma(64²) (u_min ve v_min ayrı ayrı)      <  1
                    Ghia u(x=0.5) maks |hata| (bilgi satırı, eşikli)               <= 6e-3
                    Ghia v(y=0.5) maks |hata|, v_max sapması                       yalnız raporlanır
  L3 İletim         T maks |T - T_a| [K]                                           <= 0.05
                    |ısıl dengesizlik| / (S·V + q''·A)                             <= 1e-10
  L4 Isıtılan kanal Nu_Dh yöntem 1: Tb(x) üstel uyumu (x 2.8-3.6), ref 7.5407      <= 5e-3 bağıl
                    Nu_Dh yöntem 2: boundary.vtp wallHeatFlux, yerel
                    h = q_w/(T_w - T_b(x)), Nu = h·D_h/k ortalaması (x 2.8-3.6)    <= 5e-3 bağıl
                    |ısıl dengesizlik| / duvar ısısı                               <= 1e-6
  T1b Türb. kanal   (turb_channel_20: 600x20, L/H=120, Re_m = U_b·H/nu = 68 460, k-omega SST, duvar fonksiyonu)
                    tam gelişmiş bölge x 8-11.5 m (L/H 80-115) duvar yüzleri:
                    Cf = <|tau_w,x|> / (0.5 rho U_b^2); Dean (1978) Cf = 0.073 Re_m^-0.25
                    |Cf/Cf_Dean - 1|                                                <= 0.05
                    aynı yüzlerde y+ aralığı (ölçüt geçerlilik koşulu)              50 <= y+ <= 100
                    Cf(dp/dx) = -(dp/dx)·(H/2)/(0.5 rho U_b^2), Cf(x=8)/Cf(x=11.5)-1 (gelişmişlik) yalnız rapor
                    turb_channel_20_standard (wall_function standard; İP-3 öncesi varsayılan) aynı T1b ölçütleri.
  T2  Türb. kanal   U_max/U_b (her sütunda merkez çevresi 3 noktalı parabol tepesi, x 8-11.5 ortalaması)
                                                                                    1.08 <= . <= 1.10
  T3b Çatal (ayrı)  bkz. catal_t3b(): son 500 iterasyonda debi oranı bandı <= ±%0.5, giriş basıncı bandı <= ±%1.5,
                    her alanın kalıntı düşüşü >= 0.9 x OpenFOAM simpleFoam düşüşü.

İP-3z2 ÇARPIKLIK DÜZELTMESİ SINIRLAYICI SEÇİMİ (2026-12-05; varsayılan numerics.skew_correction = limit 0.5 +
bound neighbours, bkz. docs/SOZLESME.md). Zikzak 25° (|k|/|d| = 0.233): dp/dx bağıl hata 100x20 / 200x40 / 400x80;
çatal (99 416 hücre, SST, Spalding, 2000 iterasyon, her iterasyon output.reports): son 500 iterasyon ortalaması,
bant = (maks-min)/(2|ort|), kalıntı düşüşü log10(r1/r2000)/OpenFOAM düşüşü (en küçük oran).
  seçenek                 zikzak 0°              zikzak 30° döndürülmüş   çatal oran kat2 (bant)  p_giriş Pa (bant)   düşüş min
  düzeltme yok            %55.4 / %73.0 / %82.2  -                        0.29535 (±%0.155)       45.504 (±%0.725)    0.93 Uy
  sınırsız (İP-3z)        %1.281 / %0.344 / %0.089  %1.281/%0.344/%0.087  0.30208 (±%0.083)       44.916 (±%0.304)    0.96 Uy
  (a) kırpma c=0.25       = sınırsız              = sınırsız              0.29773 (±%0.198)       45.665 (±%0.733)    0.95 Uz
  (a) kırpma c=0.5        = sınırsız              = sınırsız              0.29956 (±%0.088)       45.344 (±%0.332)    0.96 Uy
  (b) cell [P,N]          %55.4 / %73.0 / %82.2   %40.6 / %59.3 / %72.7   (koşulmadı: zikzakta düzeltmeyi siler)
  (b') neighbours         %1.217 / %0.336 / %0.088  %1.223/%0.336/%0.086  0.29906 (±%0.088)       45.438 (±%0.328)    0.96 Uy
  (c) c=0.5+neighbours *  %1.217 / %0.336 / %0.088  %1.223/%0.336/%0.086  0.29870 (±%0.098)       45.498 (±%0.375)    0.99 Ux
  (c) c=0.25+neighbours   = (b')                  = (b')                  0.29775 (±%0.177)       45.644 (±%0.613)    1.00 k
  OpenFOAM skewCorrected linear (Spalding, ayrı denetim): 0.29934 / 46.22 Pa.
Gerekçe: (b) P–N aralığı, yüz merkezi P–N doğrusu dışında olduğundan doğru düzeltmeyi de siler (L1z bozulur) -> ret.
c=0.25, |k|/|d| 0.25-0.5 aralığındaki ~960 güvenilir yüzü de kırpar ve çatalda salınım bandını ~2 katına çıkarır -> ret.
Sınırsız sürüm 338 yüzde (|k|/|d| > 0.5, en büyük 1.10) P–N segmenti dışına dışkestirim yapar ve oranı kümenin %1 dışına
iter. c=0.5, neighbours ve ikisi birlikte birbirinin %0.15'i içinde, bantlar dar, zikzak/döndürülmüş ölçütler korunur;
(c) iki bağımsız korumayı (geometrik: dışkestirim mesafesi, değer: komşu min/max dışına taşma yok) birleştirdiği için
varsayılan seçildi.

Kaynaklar:
  Ghia, U., Ghia, K. N., Shin, C. T. (1982). High-Re solutions for incompressible flow using the
    Navier-Stokes equations and a multigrid method. J. Comput. Phys. 48(3), 387-411. (Tablo I/II, Re=100)
  Marchi, C. H., Suero, R., Araki, L. K. (2009). The lid-driven square cavity flow: numerical solution
    with a 1024 x 1024 grid. J. Braz. Soc. Mech. Sci. & Eng. 31(3), 186-198.
    doi:10.1590/S1678-58782009000300004  (Tablo 6 değerleri, Tablo 7 belirsizlikleri, Re=100)
  Botella, O., Peyret, R. (1998). Benchmark spectral results on the lid-driven cavity flow.
    Computers & Fluids 27(4), 421-433. (çapraz kontrol: Marchi 2009 Tablo 11-13'te aktarılan değerler)
  Shah, R. K., London, A. L. (1978). Laminar Flow Forced Convection in Ducts. Academic Press.
    (paralel plaka, sabit duvar sıcaklığı, gelişmiş akış: Nu_Dh = 7.54070)
  Dean, R. B. (1978). Reynolds number dependence of skin friction and other bulk flow variables in
    two-dimensional rectangular duct flow. J. Fluids Eng. 100(2), 215-224. (Cf = 0.073 Re_m^-0.25,
    Re_m = U_b·2h/nu, 2h = kanal yüksekliği; U_c/U_b = 1.28 Re_m^-0.0116 -> Re_m 6.8e4'te ~1.13, SST+duvar
    fonksiyonu 20 hücrede daha düşük verir; mimar bandı 1.08-1.10)

Yalnız standart kütüphane + (isteğe bağlı) numpy kullanır.
Çıkış kodu: 0 hepsi geçti, 1 en az bir başarısızlık, 2 kullanım hatası.
"""
import copy
import json
import math
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True   # OP/ içine __pycache__ yazma
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import numpy as np
    import vturead
    HAVE_NP = True
except Exception:  # numpy yok
    HAVE_NP = False

VAKALAR = ["poiseuille", "zigzag_poiseuille", "zigzag100", "zigzag_rot30", "zigzag_rot30_100", "cavity", "cavity128",
           "cavity_simplec", "conduction", "heated_channel", "turb_channel_20", "turb_channel_20_standard"]
YAVAS = {"turb_channel_20", "turb_channel_20_standard"}          # --hizli ile atlanır
# referans_notu: referans dosyasına elle eklenen gerekçe notu (summary'de yok; karşılaştırılmaz)
ATLA = {"elapsed_s", "referans_notu"}

# karşılaştırma kuralı (bkz. belge başı)
BAGIL_TOL = 1e-8          # fiziksel: bağıl
MUTLAK_TABAN = 1e-10      # fiziksel: ölçeğe göre mutlak taban
MERTEBE_TOL = 1.0         # kalıntı/dengesizlik: |log10 farkı|
MERTEBE_TABAN = 1e-13     # kalıntı/dengesizlik: ölçeğe göre gürültü tabanı

# T1b/T2 (mimar ölçütleri)
T1_X = (8.0, 11.5)
T1_CF, T1_YP = 0.05, (50.0, 100.0)
T2_BANT = (1.08, 1.10)

# 128x128 kavite: cavity.json'dan türetilir. Yalnız n değiştirildiğinde (relax 0.7/0.3, tol 1e-6, 3000 it)
# 128² vaka 3000 iterasyonda yakınsamıyor (~47 s, artık ~2.5e-6) ve iterasyon hatası v_min sapmasını
# 64²'dekinden BÜYÜK gösteriyor. Bu yüzden relax 0.9/0.1 ve tol 1e-7 kullanılır: ~1560 iterasyon, ~28 s,
# sonuç 7000 iterasyon/tol 1e-8 koşusuyla 1e-6 içinde aynı (uzamsal hata ölçülür, iterasyon hatası değil).
KAVITE128 = {"mesh/n": [128, 128, 1], "numerics/relax": {"U": 0.9, "p": 0.1},
             "control/iterations": 4000, "control/tolerance": {"U": 1e-7, "p": 1e-7},
             "output/dir": "out_cavity128"}
# SIMPLEC (numerics.algorithm, 2026-12-12): aynı 64² kavite; gevşetme SIMPLEC varsayılanları (U 0.9, p 1.0)
KAVITE_SIMPLEC = {"numerics/algorithm": "SIMPLEC", "numerics/relax": {}, "output/dir": "out_cavity_simplec"}

# 100x20 zikzak: zigzag_poiseuille.json'dan yalnız n ve çıktı dizini değiştirilerek türetilir (ağ yakınsaması ölçütü).
ZIKZAK100 = {"mesh/n": [100, 20, 1], "output/dir": "out_zigzag100"}

# İP-3z2: 30° döndürülmüş zikzak (polyMesh yolu). (kaynak vaka, değişiklikler, açı [derece]); ağ koşu anında üretilir:
# kutu vakası --check-mesh --write-mesh ile <çalışma>/<vaka>_mesh/constant/polyMesh'e yazılır, points z ekseni
# çevresinde döndürülür (%.17g), vaka mesh.type=polyMesh ve frontBack 'empty' sınırıyla koşulur.
DONDURULMUS = {"zigzag_rot30": ("zigzag_poiseuille", {"output/dir": "out_zigzag_rot30"}, 30.0),
               "zigzag_rot30_100": ("zigzag_poiseuille", {"mesh/n": [100, 20, 1], "output/dir": "out_zigzag_rot30_100"},
                                    30.0)}

# Ghia, Ghia & Shin (1982), Re=100: u(x=0.5, y) ve v(x, y=0.5)
GHIA_U = [(0.9766, 0.84123), (0.9688, 0.78871), (0.9609, 0.73722), (0.9531, 0.68717), (0.8516, 0.23151),
          (0.7344, 0.00332), (0.6172, -0.13641), (0.5000, -0.20581), (0.4531, -0.21090), (0.2813, -0.15662),
          (0.1719, -0.10150), (0.1016, -0.06434), (0.0703, -0.04775), (0.0625, -0.04192), (0.0547, -0.03717)]
GHIA_V = [(0.9688, -0.05906), (0.9609, -0.07391), (0.9531, -0.08864), (0.9453, -0.10313), (0.9063, -0.16914),
          (0.8594, -0.22445), (0.8047, -0.24533), (0.5000, 0.05454), (0.2344, 0.17527), (0.2266, 0.17507),
          (0.1563, 0.16077), (0.0938, 0.12317), (0.0781, 0.10890), (0.0703, 0.10091), (0.0625, 0.09233)]

# Marchi, Suero & Araki (2009) Tablo 6 (1024x1024, Re=100); Tablo 7 belirsizlikleri parantezde.
MARCHI_UMIN = -0.2140417     # (1.6e-6), y = 0.45850
MARCHI_VMIN = -0.253804      # (1.1e-5), x = 0.81006
MARCHI_VMAX = 0.179572814    # (2.7e-8), x = 0.23682
# Çapraz kontrol, Botella & Peyret (1998): u_min -0.2140424 (y 0.4581), v_min -0.2538030 (x 0.8104),
# v_max 0.1795728 (x 0.2370) -> Marchi ile farklar 7e-7, 1e-6, 1e-8: 2e-3 eşiğinin çok altında.

NU_REF = 7.54070             # Shah & London (1978)

L1_DPDX, L1_PROFIL = 1e-2, 5e-3
L1Z_DPDX, L1Z_PROFIL = 2e-2, 5e-3
L2_EXT, L2_GHIA_U = 2e-3, 6e-3
L3_T, L3_DENGE = 0.05, 1e-10
L4_NU, L4_DENGE = 5e-3, 1e-6


# ---------------------------------------------------------------- summary karşılaştırma
def duzlestir(o, ad=""):
    """JSON'u (yol -> yaprak) sözlüğüne düzleştirir."""
    out = {}
    if isinstance(o, dict):
        for k, v in o.items():
            out.update(duzlestir(v, ad + "/" + k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out.update(duzlestir(v, ad + "[%d]" % i))
    else:
        out[ad] = o
    return out


def sayisal(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def yaprak(yol):
    """'/patches[2]/force[0]' -> 'force'."""
    s = yol.rsplit("/", 1)[-1]
    return s.split("[", 1)[0]


def sinif(yol):
    """atla | birebir | mertebe | fiziksel (sayısal alanlar için)."""
    y = yol.lstrip("/")
    if y in ATLA:
        return "atla"
    if y == "iterations":
        return "birebir"
    if y.startswith("residuals/") or any(s in y for s in ("mass_imbalance", "heat_imbalance", "continuity")):
        return "mertebe"
    return "fiziksel"


def olcekler(ref, yeni, vaka):
    """Grup ölçekleri (belge başındaki tablo). ref öncelikli; ref'te olmayan değer yeni'den."""
    def al(*kaynak):
        for s in kaynak:
            if s:
                yield s
    pat = [p for s in al(ref, yeni) for p in s.get("patches", [])]
    glb = {}
    for s in al(yeni, ref):          # ref en son yazılır -> öncelikli
        glb.update(s.get("global", {}))
    msh = {}
    for s in al(yeni, ref):
        msh.update(s.get("mesh", {}))
    rho = float(((vaka or {}).get("fluid") or {}).get("rho", 1.225))

    def mx(vals, yedek=0.0):
        v = [abs(float(x)) for x in vals if sayisal(x)]
        return max(v) if v and max(v) > 0 else yedek
    alan = mx([p.get("area", 0) for p in pat], 1.0)
    uref = mx([c for p in pat for c in p.get("U_avg", [])], 1.0)
    debi = mx([glb.get("inlet_mass_flow", 0)], rho * uref * alan)
    basinc = mx([glb.get("pressure_drop", 0)], 0.5 * rho * uref ** 2)
    kuvvet = mx([c for p in pat for c in p.get("force", [])], basinc * alan)
    Ts = [float(p[k]) for p in pat for k in ("T_avg_area", "T_avg_mass") if sayisal(p.get(k)) and p.get("faces")
          and p.get("type") != "empty"]
    sic = max(max(Ts) - min(Ts), 1.0) if Ts else 1.0
    isi = mx([p.get("heat_rate", 0) for p in pat] + [glb.get("heat_source_total", 0)], 1.0)
    yp = mx([p.get("yplus_max", 0) for p in pat], 1.0)
    return {"debi": debi, "basinc": basinc, "kuvvet": kuvvet, "hiz": uref, "sicaklik": sic, "isi": isi,
            "yplus": yp, "alan": alan, "hacim": mx([msh.get("volume", 0)], 1.0), "skew": 1.0, "nonorth": 90.0,
            "sayac": 0.0, "boyutsuz": 1.0}


GRUP = {"mass_flow": "debi", "inlet_mass_flow": "debi", "mass_imbalance": "debi",
        "p_avg": "basinc", "p_inlet_avg": "basinc", "p_outlet_avg": "basinc", "pressure_drop": "basinc",
        "force": "kuvvet", "U_avg": "hiz", "T_avg_area": "sicaklik", "T_avg_mass": "sicaklik",
        "heat_rate": "isi", "heat_source_total": "isi", "heat_imbalance": "isi",
        "yplus_avg": "yplus", "yplus_max": "yplus", "area": "alan", "volume": "hacim", "min_volume": "hacim",
        "max_skewness": "skew", "max_non_orthogonality_deg": "nonorth",
        "cells": "sayac", "faces": "sayac", "points": "sayac",
        "mass_imbalance_rel": "boyutsuz", "continuity": "boyutsuz"}


def grup(yol):
    if yol.lstrip("/").startswith("residuals/"):
        return "boyutsuz"
    return GRUP.get(yaprak(yol), "diger")


def alan_karsilastir(yol, a, b, olc):
    """Tek alan: (sınıf, grup, metrik, eşik, geçti). a yeni, b referans."""
    s = sinif(yol)
    g = grup(yol)
    if s == "birebir":
        return s, g, abs(float(a) - float(b)), 0.0, a == b
    if s == "mertebe":
        t = MERTEBE_TABAN * olc.get(g, 1.0)
        if t <= 0:
            t = 1e-300
        d = abs(math.log10(max(abs(float(a)), t)) - math.log10(max(abs(float(b)), t)))
        return s, g, d, MERTEBE_TOL, d <= MERTEBE_TOL
    a, b = float(a), float(b)
    izin = BAGIL_TOL * max(abs(a), abs(b)) + MUTLAK_TABAN * (olc[g] if g in olc else max(abs(a), abs(b)))
    fark = abs(a - b)
    oran = 0.0 if fark == 0 else (fark / izin if izin > 0 else float("inf"))
    return s, g, oran, 1.0, oran <= 1.0


def karsilastir(yeni, ref, vaka=None):
    """Alan alan karşılaştırma. Döner: (satırlar, özet).
    satır = (yol, sınıf, grup, eski, yeni, metrik, eşik, geçti); sayısal olmayan farklar sınıf 'metin'.
    özet = {sınıf: (alan sayısı, en kötü metrik, en kötü yol, kalan sayısı)}."""
    fy, fr = duzlestir(yeni), duzlestir(ref)
    olc = olcekler(ref, yeni, vaka)
    satirlar = []
    ozet = {}
    for k in sorted(set(fy) | set(fr)):
        if k.lstrip("/") in ATLA:
            continue
        if k not in fy or k not in fr:
            satirlar.append((k, "metin", "-", fr.get(k, "(yok)"), fy.get(k, "(yok)"), float("nan"), "-", False))
            o = ozet.setdefault("metin", [0, 0.0, "-", 0]); o[0] += 1; o[3] += 1
            continue
        a, b = fy[k], fr[k]
        if sayisal(a) and sayisal(b):
            s, g, m, e, gec = alan_karsilastir(k, a, b, olc)
            satirlar.append((k, s, g, b, a, m, e, gec))
            o = ozet.setdefault(s, [0, 0.0, "-", 0])
            o[0] += 1
            if m > o[1] or o[2] == "-":
                o[1], o[2] = m, k
            if not gec:
                o[3] += 1
        else:
            gec = a == b
            satirlar.append((k, "metin", "-", b, a, 0.0 if gec else float("nan"), "-", gec))
            o = ozet.setdefault("metin", [0, 0.0, "-", 0]); o[0] += 1
            if not gec:
                o[3] += 1
    return satirlar, ozet


def fark_raporu(v, satirlar, tumu=False):
    """Değişen (ya da tumu=True ise tüm) alanları basar."""
    print("\n--- FARK RAPORU: %s (eski = referans, yeni = bu koşu) ---" % v)
    print("  %-44s %-8s %-8s %-20s %-20s %-10s %-7s %s" % ("alan", "sınıf", "grup", "eski", "yeni", "metrik",
                                                           "eşik", "durum"))
    n = 0
    for (k, s, g, b, a, m, e, gec) in satirlar:
        if not tumu and gec and (a == b):
            continue
        n += 1
        fs = lambda x: ("%.12g" % x) if sayisal(x) else str(x)[:20]
        ms = "%.3e" % m if m == m else "-"
        es = ("%g" % e) if sayisal(e) else e
        print("  %-44s %-8s %-8s %-20s %-20s %-10s %-7s %s" % (k[:44], s, g, fs(b), fs(a), ms, es,
                                                              "GEÇTI" if gec else "KALDI"))
    if n == 0:
        print("  (tüm alanlar birebir aynı; elapsed_s hariç)")


# ---------------------------------------------------------------- ölçüt yardımcıları
def satir(ad, val, esik, kip="<="):
    """(ölçüt, değer, eşik, kip). kip: '<=' / '<' eşikli, 'bilgi' eşiksiz."""
    return (ad, val, esik, kip)


def yukle(d, out, ad):
    return vturead.read(os.path.join(d, out, ad))


def summary(d, out):
    return json.load(open(os.path.join(d, out, "summary.json"), encoding="utf-8"))


def tepe(x, f, isaret):
    """Ayrık en küçük (isaret=+1) / en büyük (isaret=-1) noktaya üç noktalı parabol uydurup tepe değerini döndürür."""
    i = int(np.argmin(isaret * f))
    i = min(max(i, 1), len(f) - 2)
    a = np.polyfit(x[i - 1:i + 2], f[i - 1:i + 2], 2)
    xs = -a[1] / (2.0 * a[0])
    return float(np.polyval(a, xs)), float(xs)


# ---------------------------------------------------------------- L1
def poiseuille_hata(d, out, aci=0.0):
    """(dp/dx bağıl hata, profil en büyük sapma, en kötü sütun x). Hücre merkezi = köşe ortalaması (vturead): dik ve
    zikzak ağda sütunlar aynı x'te; zikzak duvar satırı yamuklarında ağırlık merkezinden sapma s²/(6Δy) (~0.04Δy).
    aci != 0: ağ z çevresinde 'aci' derece döndürülmüş; merkezler ve U -aci ile geri döndürülür, sütunlar 1e-7
    toleransla gruplanır (döndürme yuvarlaması)."""
    v = yukle(d, out, "result.vtu")
    c = vturead.cell_centres(v)
    U, p = v["cell"]["U"], v["cell"]["p"]
    tol, hane = 1e-9, 12
    if aci:
        a = math.radians(-aci)
        R = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
        c, U = c @ R.T, U @ R.T
        tol, hane = 1e-7, 9
    H, mu, Ub = 0.1, 0.01, 0.1
    umax = 1.5 * Ub
    gelismis = (c[:, 0] > 0.5) & (c[:, 0] < 0.9)
    xs = np.unique(np.round(c[gelismis, 0], hane))
    # dp/dx: her x sütununda ortalama p; eğim doğrusal uyum
    pm = np.array([p[gelismis & (np.abs(c[:, 0] - x) < tol)].mean() for x in xs])
    egim = np.polyfit(xs, pm, 1)[0]
    ana = -12.0 * mu * Ub / H ** 2
    r1 = abs(egim - ana) / abs(ana)
    # profil: gelişmiş bölgedeki her sütunda max|u-u_a|/u_max; en kötü sütun
    en, xen = -1.0, None
    for x in xs:
        m = np.abs(c[:, 0] - x) < tol
        y = c[m, 1]
        ua = umax * (1.0 - (2.0 * y / H - 1.0) ** 2)
        e = float(np.max(np.abs(U[m, 0] - ua)) / umax)
        if e > en:
            en, xen = e, x
    return r1, en, xen


def olcut_poiseuille(d):
    r1, en, xen = poiseuille_hata(d, "out_poiseuille")
    return [satir("L1 dp/dx bağıl hata (x 0.5-0.9)", r1, L1_DPDX),
            satir("L1 profil max|u-u_a|/u_max (en kötü sütun x=%.3f)" % xen, en, L1_PROFIL)]


def olcut_zigzag(d):
    r2, en, xen = poiseuille_hata(d, "out_zigzag_poiseuille")
    r1, _, _ = poiseuille_hata(d, "out_zigzag100")
    return [satir("L1z zikzak 25° 200x40 dp/dx bağıl hata (x 0.5-0.9)", r2, L1Z_DPDX),
            satir("L1z zikzak 200x40 profil max|u-u_a|/u_max (x=%.3f)" % xen, en, L1Z_PROFIL),
            satir("L1z zikzak 100x20 dp/dx bağıl hata (bilgi)", r1, None, "bilgi"),
            satir("L1z hata oranı 200x40/100x20 (<1: ağla azalır)", r2 / max(r1, 1e-300), 1.0, "<")]


def olcut_zigzag_rot(d):
    r2, en, xen = poiseuille_hata(d, "out_zigzag_rot30", 30.0)
    r1, _, _ = poiseuille_hata(d, "out_zigzag_rot30_100", 30.0)
    return [satir("L1r döndürülmüş (30°) zikzak 200x40 dp/dx bağıl hata", r2, L1Z_DPDX),
            satir("L1r döndürülmüş 200x40 profil max|u-u_a|/u_max (x'=%.3f)" % xen, en, L1Z_PROFIL),
            satir("L1r döndürülmüş 100x20 dp/dx bağıl hata (bilgi)", r1, None, "bilgi"),
            satir("L1r hata oranı 200x40/100x20 (<1: ağla azalır)", r2 / max(r1, 1e-300), 1.0, "<")]


def dondurulmus_ag(cozucu, cal, v, c):
    """DONDURULMUS vakası için polyMesh'i üretir (kutu ağı yaz + döndür) ve vaka sözlüğünü polyMesh'e çevirir."""
    aci = DONDURULMUS[v][2]
    pm = os.path.join(cal, v + "_mesh", "constant", "polyMesh")
    if os.path.isdir(pm):
        shutil.rmtree(pm)
    os.makedirs(pm)
    kutu = os.path.join(cal, v + "_kutu.json")
    ck = copy.deepcopy(c)
    ck["output"]["dir"] = c["output"]["dir"] + "_kutu"
    with open(kutu, "w", encoding="utf-8") as f:
        json.dump(ck, f, indent=1, ensure_ascii=False)
    with open(os.path.join(cal, v + "_kutu.log"), "w", encoding="utf-8") as f:
        r = subprocess.run([cozucu, kutu, "--check-mesh", "--write-mesh", pm], stdout=f, stderr=subprocess.STDOUT)
    if r.returncode != 0 or not os.path.isfile(os.path.join(pm, "points")):
        raise RuntimeError("polyMesh yazılamadı (%s)" % v)
    yol = os.path.join(pm, "points")
    t = open(yol, encoding="utf-8").read()
    a = math.radians(aci)
    ca, sa = math.cos(a), math.sin(a)
    i = t.index("(\n") + 2
    satirlar = t[i:].split("\n")
    for j, l in enumerate(satirlar):
        if l.startswith("(") and l.endswith(")"):
            x, y, z = (float(q) for q in l[1:-1].split())
            satirlar[j] = "(%.17g %.17g %.17g)" % (ca * x - sa * y, sa * x + ca * y, z)
    with open(yol, "w", encoding="utf-8") as f:
        f.write(t[:i] + "\n".join(satirlar))
    c["mesh"] = {"type": "polyMesh", "path": pm}
    c["boundaries"]["frontBack"] = {"type": "empty"}
    return c


# ---------------------------------------------------------------- L2
def kavite_merkez(d, out):
    """x=0.5'te u(y) ve y=0.5'te v(x) (iki orta sütun/satır ortalaması; n çift)."""
    v = yukle(d, out, "result.vtu")
    c = vturead.cell_centres(v)
    U = v["cell"]["U"]
    xm = np.unique(np.round(c[:, 0], 12))
    ys = np.unique(np.round(c[:, 1], 12))
    nx, ny = len(xm), len(ys)
    o = np.lexsort((c[:, 0], c[:, 1]))           # önce y, sonra x sıralı yapısal dizilim
    Ux = U[o, 0].reshape(ny, nx)
    Uy = U[o, 1].reshape(ny, nx)
    u = 0.5 * (Ux[:, nx // 2 - 1] + Ux[:, nx // 2])
    w = 0.5 * (Uy[ny // 2 - 1, :] + Uy[ny // 2, :])
    return xm, ys, u, w


def kavite_uclar(d, out):
    xm, ys, u, w = kavite_merkez(d, out)
    umin, _ = tepe(ys, u, +1)
    vmin, _ = tepe(xm, w, +1)
    vmax, _ = tepe(xm, w, -1)
    return {"umin": abs(umin - MARCHI_UMIN), "vmin": abs(vmin - MARCHI_VMIN), "vmax": abs(vmax - MARCHI_VMAX),
            "deg": (umin, vmin, vmax)}


def olcut_cavity(d):
    xm, ys, u, w = kavite_merkez(d, "out_cavity")
    ye = np.concatenate([[0.0], ys, [1.0]])
    ue = np.concatenate([[0.0], u, [1.0]])
    eu = max(abs(float(np.interp(y, ye, ue)) - g) for y, g in GHIA_U)
    xe = np.concatenate([[0.0], xm, [1.0]])
    we = np.concatenate([[0.0], w, [0.0]])
    ev = max(abs(float(np.interp(x, xe, we)) - g) for x, g in GHIA_V)
    s = kavite_uclar(d, "out_cavity")
    um, vn, vx = s["deg"]
    return [satir("L2 64² |u_min-ref| (u_min=%.6f; Marchi 2009)" % um, s["umin"], L2_EXT),
            satir("L2 64² |v_min-ref| (v_min=%.6f; Marchi 2009)" % vn, s["vmin"], L2_EXT),
            satir("L2 64² |v_max-ref| (v_max=%.6f; bilgi)" % vx, s["vmax"], None, "bilgi"),
            satir("L2 Ghia u(x=0.5) maks |hata| (bilgi satırı)", eu, L2_GHIA_U),
            satir("L2 Ghia v(y=0.5) maks |hata| (yalnız rapor)", ev, None, "bilgi")]


def olcut_cavity128(d):
    s64 = kavite_uclar(d, "out_cavity")
    s128 = kavite_uclar(d, "out_cavity128")
    um, vn, vx = s128["deg"]
    return [satir("L2 128² |u_min-ref| (u_min=%.6f)" % um, s128["umin"], None, "bilgi"),
            satir("L2 128² |v_min-ref| (v_min=%.6f)" % vn, s128["vmin"], None, "bilgi"),
            satir("L2 128² |v_max-ref| (v_max=%.6f)" % vx, s128["vmax"], None, "bilgi"),
            satir("L2 sapma oranı u_min 128²/64² (<1: ağla azalır)", s128["umin"] / max(s64["umin"], 1e-300), 1.0, "<"),
            satir("L2 sapma oranı v_min 128²/64² (<1: ağla azalır)", s128["vmin"] / max(s64["vmin"], 1e-300), 1.0, "<")]


# ---------------------------------------------------------------- L3
def olcut_cavity_simplec(d):
    """SIMPLEC: aynı çözüm (merkez hattı uçları SIMPLE'a göre <= 2e-4), Marchi'ye göre 64² eşiği, iterasyon <= SIMPLE/2."""
    s = kavite_uclar(d, "out_cavity_simplec")
    s0 = kavite_uclar(d, "out_cavity")
    um, vn, _ = s["deg"]
    um0, vn0, _ = s0["deg"]
    it = summary(d, "out_cavity_simplec")["iterations"]
    it0 = summary(d, "out_cavity")["iterations"]
    return [satir("L2s SIMPLEC |u_min-ref| (u_min=%.6f; Marchi 2009)" % um, s["umin"], L2_EXT),
            satir("L2s SIMPLEC |v_min-ref| (v_min=%.6f)" % vn, s["vmin"], L2_EXT),
            satir("L2s SIMPLEC-SIMPLE max(|Δu_min|, |Δv_min|)", max(abs(um - um0), abs(vn - vn0)), 2e-4),
            satir("L2s iterasyon oranı SIMPLEC/SIMPLE (%d / %d)" % (it, it0), it / max(it0, 1), 0.5)]


def olcut_conduction(d, vaka):
    v = yukle(d, "out_conduction", "result.vtu")
    c = vturead.cell_centres(v)
    T = v["cell"]["T"]
    k = vaka["fluid"]["k"]
    S = vaka["physics"]["heat_source"]
    qw = vaka["boundaries"]["hot"]["heat_flux"]
    Tc = vaka["boundaries"]["cold"]["wall_temperature"]
    L = vaka["mesh"]["max"][0] - vaka["mesh"]["min"][0]
    a = -qw / k
    b = Tc + S / (2 * k) * L ** 2 - a * L
    Ta = -S / (2 * k) * c[:, 0] ** 2 + a * c[:, 0] + b
    e = float(np.max(np.abs(T - Ta)))
    s = summary(d, "out_conduction")
    SV = s["global"]["heat_source_total"]                       # S·V
    Ahot = [p["area"] for p in s["patches"] if p["name"] == "hot"][0]
    toplam = abs(SV) + abs(qw * Ahot)                           # S·V + q''·A
    hi = abs(s["global"]["heat_imbalance"]) / toplam
    return [satir("L3 T maks |T-T_a| [K]", e, L3_T),
            satir("L3 |ısıl dengesizlik|/(S·V+q''·A) (=%.4g W)" % toplam, hi, L3_DENGE)]


# ---------------------------------------------------------------- L4
def olcut_heated(d, vaka):
    v = yukle(d, "out_heated_channel", "result.vtu")
    c = vturead.cell_centres(v)
    U, T = v["cell"]["U"], v["cell"]["T"]
    H = vaka["mesh"]["max"][1] - vaka["mesh"]["min"][1]
    Tw = vaka["boundaries"]["walls"]["wall_temperature"]
    rho, cp, k = vaka["fluid"]["rho"], vaka["fluid"]["cp"], vaka["fluid"]["k"]
    Ub = vaka["boundaries"]["inlet"]["velocity_magnitude"]
    Dh = 2.0 * H
    x0, x1 = 2.8, 3.6
    xs = np.unique(np.round(c[:, 0], 12))
    Tb = {}
    for x in xs:
        m = np.abs(c[:, 0] - x) < 1e-9
        Tb[round(float(x), 9)] = float(np.sum(U[m, 0] * T[m]) / np.sum(U[m, 0]))
    sel = [x for x in xs if x0 <= x <= x1]
    # yöntem 1: m' cp dTb/dx = h P (Tw-Tb), m' = rho Ub H, P = 2 (birim derinlik)
    egim = np.polyfit(sel, np.log(Tw - np.array([Tb[round(float(x), 9)] for x in sel])), 1)[0]
    h1 = -egim * rho * Ub * H * cp / 2.0
    nu1 = h1 * Dh / k
    # yöntem 2: duvar yüzlerinde yerel h = q_w / (T_w - T_b(x))
    sm = summary(d, "out_heated_channel")
    adlar = [p["name"] for p in sm["patches"]]
    b = yukle(d, "out_heated_channel", "boundary.vtp")
    bc = vturead.cell_centres(b)
    mw = b["cell"]["patchId"] == adlar.index("walls")
    xw, qw, Twf = bc[mw, 0], b["cell"]["wallHeatFlux"][mw], b["cell"]["T"][mw]
    ms = (xw >= x0) & (xw <= x1)
    nul = np.array([q / (tw - Tb[round(float(x), 9)]) * Dh / k for x, q, tw in zip(xw[ms], qw[ms], Twf[ms])])
    nu2 = float(np.mean(nul))
    qd = sum(p["heat_rate"] for p in sm["patches"] if p["type"].startswith("wall"))
    dh = abs(sm["global"]["heat_imbalance"]) / max(abs(qd), 1e-300)
    return [satir("L4 Nu_Dh yöntem 1 (Tb üstel uyum) = %.5f; bağıl hata" % nu1, abs(nu1 - NU_REF) / NU_REF, L4_NU),
            satir("L4 Nu_Dh yöntem 2 (wallHeatFlux, %d yüz) = %.5f; bağıl hata" % (len(nul), nu2),
                  abs(nu2 - NU_REF) / NU_REF, L4_NU),
            satir("L4 yöntem 2 yerel Nu yayılımı (max-min)/ref", float(np.ptp(nul)) / NU_REF, None, "bilgi"),
            satir("L4 |ısıl dengesizlik|/duvar ısısı", dh, L4_DENGE)]


# ---------------------------------------------------------------- T1b / T2 (türbülanslı kanal)
def olcut_turb_kanal(d, vaka):
    out = vaka["output"]["dir"]
    H = vaka["mesh"]["max"][1] - vaka["mesh"]["min"][1]
    rho, mu = vaka["fluid"]["rho"], vaka["fluid"]["mu"]
    Ub = vaka["boundaries"]["inlet"]["velocity_magnitude"]
    nu = mu / rho
    Rem = Ub * H / nu                              # Dean: Re_m = U_b * 2h / nu, 2h = H
    cf_dean = 0.073 * Rem ** -0.25
    qd = 0.5 * rho * Ub ** 2
    x0, x1 = T1_X
    sm = summary(d, out)
    adlar = [p["name"] for p in sm["patches"]]
    b = yukle(d, out, "boundary.vtp")
    bc = vturead.cell_centres(b)
    mw = (b["cell"]["patchId"] == adlar.index("walls")) & (bc[:, 0] >= x0) & (bc[:, 0] <= x1)
    tw = np.abs(b["cell"]["wallShearStress"][mw, 0])
    cf = float(np.mean(tw)) / qd
    yp = b["cell"]["yPlus"][mw]
    ypmin, ypmax = float(np.min(yp)), float(np.max(yp))
    # gelişmişlik: x0 ve x1 yakınındaki yüzlerin Cf oranı
    xw = bc[mw, 0]
    cf0 = float(np.mean(tw[np.abs(xw - xw.min()) < 1e-9])) / qd
    cf1 = float(np.mean(tw[np.abs(xw - xw.max()) < 1e-9])) / qd
    # hacim alanı: dp/dx ve U_max/U_b
    v = yukle(d, out, "result.vtu")
    c = vturead.cell_centres(v)
    U, p = v["cell"]["U"], v["cell"]["p"]
    sel = (c[:, 0] >= x0) & (c[:, 0] <= x1)
    xs = np.unique(np.round(c[sel, 0], 12))
    pm, oran = [], []
    for x in xs:
        m = np.abs(c[:, 0] - x) < 1e-9
        o = np.argsort(c[m, 1])
        y, u = c[m, 1][o], U[m, 0][o]
        pm.append(float(np.mean(p[m])))
        um, _ = tepe(y, u, -1)
        ub = float(np.mean(u))                     # düzgün y aralığı: hücre ortalaması = U_b
        oran.append(um / ub)
    egim = np.polyfit(xs, pm, 1)[0]
    cf_dp = -egim * (H / 2.0) / qd
    r = float(np.mean(oran))
    g2 = T2_BANT[0] <= r <= T2_BANT[1]
    return [satir("T1b Cf=%.5e (x %.1f-%.1f), Dean %.5e (Re_m=%.0f); |Cf/Cf_D-1|" % (cf, x0, x1, cf_dean, Rem),
                  abs(cf / cf_dean - 1.0), T1_CF),
            satir("T1b y+ en küçük (aynı yüzler; >= %g)" % T1_YP[0], ypmin, T1_YP[0], ">="),
            satir("T1b y+ en büyük (aynı yüzler; <= %g)" % T1_YP[1], ypmax, T1_YP[1]),
            satir("T1b Cf(dp/dx)=%.5e; |Cf(dp/dx)/Cf_D-1|" % cf_dp, abs(cf_dp / cf_dean - 1.0), None, "bilgi"),
            satir("T1b gelişmişlik Cf(x=%.2f)/Cf(x=%.2f)-1" % (float(xw.min()), float(xw.max())),
                  cf0 / cf1 - 1.0, None, "bilgi"),
            satir("T2 U_max/U_b (x %.1f-%.1f ort., bant %.2f-%.2f)" % (x0, x1, T2_BANT[0], T2_BANT[1]), r,
                  T2_BANT, "aralik")]


# ---------------------------------------------------------------- koşu
def calistir(cozucu, vaka_json, log):
    with open(log, "w", encoding="utf-8") as f:
        r = subprocess.run([cozucu, vaka_json], stdout=f, stderr=subprocess.STDOUT)
    return r.returncode


def vaka_json(v):
    """Vaka sözlüğü (cavity128 cavity.json'dan, zigzag100 zigzag_poiseuille.json'dan türetilir)."""
    turev = {"cavity128": ("cavity", KAVITE128), "zigzag100": ("zigzag_poiseuille", ZIKZAK100),
             "cavity_simplec": ("cavity", KAVITE_SIMPLEC)}
    turev.update({k: (a, b) for k, (a, b, _) in DONDURULMUS.items()})
    if v in turev:
        kaynak, degisim = turev[v]
        c = json.load(open(os.path.join(HERE, "cases", kaynak + ".json"), encoding="utf-8"))
        c = copy.deepcopy(c)
        for yol, deger in degisim.items():
            a, b = yol.split("/")
            c.setdefault(a, {})[b] = deger
        return c
    return json.load(open(os.path.join(HERE, "cases", v + ".json"), encoding="utf-8"))


# ---------------------------------------------------------------- T3b çatal (regresyona girmez)
CATAL_OF_DUSUS = {"Ux": 2.96, "Uy": 2.39, "Uz": 3.52, "p": 2.16, "k": 2.92, "omega": 2.87}
CATAL_ITER, CATAL_PENCERE = 2000, 500
T3B_ORAN, T3B_PIN, T3B_DUSUS = 0.005, 0.015, 0.9


def catal_vaka(mesh_dir, n, out):
    """Çatal SST vakası (mimar tanımı): giriş 5 m/s I=%5 L=0.007; outlet_kat2 geri akış L=0.0035; çıkışlar 0 Pa;
    rho 1.225, mu 1.7894e-5; linearUpwind; relax 0.7/0.3/0.8; VTU kapalı. Toleranslar 1e-12: hep n iterasyon koşar."""
    return {
        "schema": "oscar-private-case/1",
        "mesh": {"type": "polyMesh", "path": os.path.abspath(mesh_dir)},
        "physics": {"flow": True, "energy": False, "turbulence": "k-omega-sst"},
        "turbulence": {"intensity": 0.05, "length_scale": 0.007},
        "fluid": {"rho": 1.225, "mu": 1.7894e-05},
        "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 5.0, "turbulent_intensity": 0.05,
                                 "length_scale": 0.007},
                       "outlet_ana": {"type": "pressure-outlet", "pressure": 0},
                       "outlet_kat2": {"type": "pressure-outlet", "pressure": 0, "length_scale": 0.0035},
                       "duvar": {"type": "wall"}, "walls": {"type": "wall"}},
        "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3, "turbulence": 0.8}},
        "control": {"iterations": int(n), "log_interval": 100,
                    "tolerance": {"U": 1e-12, "p": 1e-12, "turbulence": 1e-12, "continuity": 1e-12}},
        "output": {"dir": out, "vtu": False}}


def catal_t3b(cozucu, cal, mesh_dir, noktalar, isci):
    """T3b: son 500 iterasyondaki (1500..2000) debi oranı ve giriş basıncı bandı + kalıntı düşüşü.

    Yöntem (v0.1 sözleşmesi gereği): summary.json ve 'Rapor' satırları yalnız koşu SONUNDA yazılır,
    control.write_interval etkisizdir; stdout ilerleme satırında yama büyüklüğü yoktur. Durdurma dosyası da
    koşuyu bitirir (sürdürme/yeniden başlatma yok). Bu yüzden band, AYNI vakanın farklı iterasyon sınırlarıyla
    (varsayılan 1500,1550,...,2000 = 11 nokta) ayrı ayrı koşulmasıyla örneklenir: çözücü seri ve deterministtir,
    iterasyon sınırı yalnız döngü sınırıdır (Solver::run), dolayısıyla N iterasyonluk koşunun sonucu 2000
    iterasyonluk koşunun N. iterasyondaki durumuyla aynıdır. Koşular 'isci' kadar paralel çalışır.
    Kalıntı düşüşü 2000 iterasyonluk koşunun residuals.csv'sinden: log10(r_1 / r_son) (OpenFOAM log'undaki
    'Initial residual' ile aynı tanım: ilk / son).
    Debi oranı = mdot(outlet_kat2) / |mdot(inlet)|; band = (en büyük - en küçük) / (2 |ortalama|).
    Süre: ~0.35-0.45 s/iterasyon (99 416 hücre, seri); 11 nokta = 19 250 iterasyon -> 2 boş çekirdekte ~1 saat.
    Doğrulama (D-1, 2026-12-05): N=1500 ve N=2000 koşularının yama debi/basınçları, her iterasyonda rapor basan
    salt-okunur ölçüm kopyasının (bulutta, src'ye dokunmadan) aynı iterasyondaki değerleriyle 12 hanede aynı;
    residuals.csv 2000 satır birebir -> önek koşusu yöntemi geçerli. Kalıntılar son 500 iterasyonda ~2 kat
    salındığından tek-nokta 'son' kalıntısına dayalı düşüş +-0.15 dekad oynar (Uy sınıra en yakın alan)."""
    import concurrent.futures as cf
    import time
    d = os.path.join(cal, "catal")
    os.makedirs(d, exist_ok=True)

    def kos(n):
        out = "out_catal_%d" % n
        js = os.path.join(d, "catal_%d.json" % n)
        with open(js, "w", encoding="utf-8") as f:
            json.dump(catal_vaka(mesh_dir, n, out), f, indent=1)
        od = os.path.join(d, out)
        if os.path.isdir(od):
            shutil.rmtree(od)
        t = time.time()
        rc = calistir(cozucu, js, os.path.join(d, "catal_%d.log" % n))
        return n, rc, time.time() - t, od
    sonuc, ok = [], True
    with cf.ThreadPoolExecutor(max_workers=max(1, isci)) as ex:
        kosular = sorted(ex.map(kos, sorted(noktalar, reverse=True)))
    veri = {}
    for n, rc, sure, od in kosular:
        sp = os.path.join(od, "summary.json")
        if rc != 0 or not os.path.isfile(sp):
            sonuc.append(("catal", "koşu N=%d çıkış kodu" % n, rc, "= 0", "KALDI"))
            ok = False
            continue
        s = json.load(open(sp, encoding="utf-8"))
        pt = {p["name"]: p for p in s["patches"]}
        mi = abs(pt["inlet"]["mass_flow"])
        veri[n] = (pt["outlet_kat2"]["mass_flow"] / mi, s["global"]["p_inlet_avg"], s["iterations"], sure, od)
        print("catal N=%4d  it=%d  süre %.0f s  oran_kat2 %.8f  p_giris %.6f Pa" %
              (n, s["iterations"], sure, veri[n][0], veri[n][1]))
    if len(veri) < 2:
        sonuc.append(("catal", "T3b band: yeterli koşu yok", float("nan"), "-", "KALDI"))
        return sonuc, False
    ns = sorted(veri)
    for n in ns:
        if veri[n][2] != n:
            sonuc.append(("catal", "N=%d iterasyon sayısı (erken bitti)" % n, veri[n][2], "= %d" % n, "KALDI"))
            ok = False
    oran = [veri[n][0] for n in ns]
    pin = [veri[n][1] for n in ns]

    def bant(x):
        m = sum(x) / len(x)
        return (max(x) - min(x)) / (2.0 * abs(m)), m
    bo, mo = bant(oran)
    bp, mp = bant(pin)
    g1, g2 = bo <= T3B_ORAN, bp <= T3B_PIN
    ok = ok and g1 and g2
    sonuc.append(("catal", "T3b noktalar N=%d..%d (%d koşu)" % (ns[0], ns[-1], len(ns)), len(ns), ">= 10",
                  "GEÇTI" if len(ns) >= 10 else "KALDI"))
    ok = ok and len(ns) >= 10
    sonuc.append(("catal", "T3b debi oranı kat2/giriş bandı (ort %.6f)" % mo, bo, "<= %.3g" % T3B_ORAN,
                  "GEÇTI" if g1 else "KALDI"))
    sonuc.append(("catal", "T3b giriş basıncı bandı (ort %.4f Pa)" % mp, bp, "<= %.3g" % T3B_PIN,
                  "GEÇTI" if g2 else "KALDI"))
    # kalıntı düşüşü: en büyük N koşusunun residuals.csv'si
    son = ns[-1]
    hp = os.path.join(veri[son][4], "residuals.csv")
    satirlar = [l.strip().split(",") for l in open(hp, encoding="utf-8") if l.strip()]
    bas, ilk, sonr = satirlar[0], satirlar[1], satirlar[-1]
    for ad, ref in CATAL_OF_DUSUS.items():
        if ad not in bas:
            sonuc.append(("catal", "T3b kalıntı düşüşü %s (sütun yok)" % ad, float("nan"), "-", "KALDI"))
            ok = False
            continue
        j = bas.index(ad)
        r0, r1 = float(ilk[j]), float(sonr[j])
        dus = math.log10(r0 / r1) if r0 > 0 and r1 > 0 else float("nan")
        g = dus == dus and dus >= T3B_DUSUS * ref
        ok = ok and g
        sonuc.append(("catal", "T3b %s düşüşü log10(r1/r%d) (OF %.2f; oran %.2f)" % (ad, son, ref, dus / ref),
                      dus, ">= %.3g" % (T3B_DUSUS * ref), "GEÇTI" if g else "KALDI"))
    sonuc.append(("catal", "N=%d koşu süresi [s]" % son, veri[son][3], "-", "BİLGİ"))
    return sonuc, ok


# ---------------------------------------------------------------- ana akış
def tablo(sonuc):
    print("%-24s | %-64s | %-11s | %-11s | %s" % ("vaka", "ölçüt", "değer", "eşik", "durum"))
    print("-" * 129)
    for (v, ad, val, esik, d) in sonuc:
        print("%-24s | %-64s | %-11.4e | %-11s | %s" % (v, ad[:64], val, esik, d))


def degerlendir(v, satirlar, sonuc):
    """Normal kipte bir vakanın kural satırları + geçti mi."""
    ok = True
    for (s, ad) in (("fiziksel", "fiziksel"), ("mertebe", "kalıntı/dengesizlik mertebe"),
                    ("birebir", "iterasyon birebir"), ("metin", "sayısal olmayan alanlar birebir")):
        sat = [r for r in satirlar if r[1] == s]
        if not sat:
            continue
        kalan = [r for r in sat if not r[7]]
        g = not kalan
        ok = ok and g
        if s == "fiziksel":
            en = max(sat, key=lambda r: r[5])
            ey = en[0] if en[5] > 0 else "(hepsi birebir)"
            sonuc.append((v, "ref. fiziksel %d alan, en kötü oran: %s" % (len(sat), ey), en[5], "<= 1",
                          "GEÇTI" if g else "KALDI"))
        elif s == "mertebe":
            en = max(sat, key=lambda r: r[5])
            ey = en[0] if en[5] > 0 else "(hepsi aynı)"
            sonuc.append((v, "ref. mertebe %d alan, |Δlog10| en kötü: %s" % (len(sat), ey), en[5],
                          "<= %g" % MERTEBE_TOL, "GEÇTI" if g else "KALDI"))
        elif s == "birebir":
            r = sat[0]
            sonuc.append((v, "ref. iterasyon %s -> %s" % (r[3], r[4]), r[5], "= 0", "GEÇTI" if g else "KALDI"))
        else:
            sonuc.append((v, "ref. metin %d alan, uyuşmayan %d" % (len(sat), len(kalan)), float(len(kalan)), "= 0",
                          "GEÇTI" if g else "KALDI"))
    return ok


def main(argv):
    import time
    t_bas = time.time()
    ref_olustur = "--referans-olustur" in argv
    zorla = "--zorla" in argv
    hizli = "--hizli" in argv
    catal, noktalar, isci = None, None, os.cpu_count() or 1
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--referans-olustur", "--zorla", "--hizli"):
            pass
        elif a == "--tolerans" and i + 1 < len(argv):
            i += 1
            print("NOT: --tolerans artık kullanılmıyor (karşılaştırma kuralı sabit; bkz. belge başı)")
        elif a == "--catal" and i + 1 < len(argv):
            i += 1
            catal = argv[i]
        elif a == "--catal-noktalar" and i + 1 < len(argv):
            i += 1
            b, s, adim = (int(x) for x in argv[i].split(":"))
            noktalar = list(range(b, s + 1, adim))
        elif a == "--is" and i + 1 < len(argv):
            i += 1
            isci = int(argv[i])
        elif a.startswith("--"):
            print("HATA: bilinmeyen seçenek " + a)
            return 2
        else:
            pos.append(a)
        i += 1
    if not pos or pos[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    cozucu = os.path.abspath(pos[0])
    cal = os.path.abspath(pos[1]) if len(pos) > 1 else os.path.join(os.path.expanduser("~"), "op_runs")
    op = os.path.dirname(HERE)
    if os.path.commonpath([cal, op]) == op:
        print("HATA: çalışma dizini OP/ içinde olamaz: " + cal)
        return 2
    if not os.path.isfile(cozucu):
        print("HATA: çözücü bulunamadı: " + cozucu)
        return 2
    os.makedirs(cal, exist_ok=True)
    print("Çözücü: %s\nÇalışma dizini: %s\nnumpy: %s\n" % (cozucu, cal, "var" if HAVE_NP else "YOK (yalnız summary kipi)"))

    if catal is not None:
        if not os.path.isdir(catal):
            print("HATA: polyMesh dizini yok: " + catal)
            return 2
        if noktalar is None:
            noktalar = list(range(CATAL_ITER - CATAL_PENCERE, CATAL_ITER + 1, 50))
        sonuc, ok = catal_t3b(cozucu, cal, catal, noktalar, isci)
        tablo(sonuc)
        print("\nToplam süre: %.0f s\nGENEL (T3b): %s" % (time.time() - t_bas, "GEÇTI" if ok else "KALDI"))
        return 0 if ok else 1

    sonuc = []   # (vaka, ölçüt, değer, eşik metni, durum)
    ok = True
    vakalar = {}
    basarili = set()
    kos = [v for v in VAKALAR if not (hizli and v in YAVAS)]
    for v in VAKALAR:
        if v not in kos:
            sonuc.append((v, "--hizli: atlandı", float("nan"), "-", "ATLANDI"))
    for v in kos:
        cj = vaka_json(v)
        if v in DONDURULMUS:
            try:
                cj = dondurulmus_ag(cozucu, cal, v, cj)
            except Exception as ex:
                sonuc.append((v, "döndürülmüş ağ üretilemedi: %s" % ex, float("nan"), "-", "KALDI"))
                ok = False
                continue
        vakalar[v] = cj
        hedef = os.path.join(cal, v + ".json")
        with open(hedef, "w", encoding="utf-8") as f:
            json.dump(cj, f, indent=1, ensure_ascii=False)
        od = os.path.join(cal, cj["output"]["dir"])
        if os.path.isdir(od):
            shutil.rmtree(od)
        t0 = time.time()
        rc = calistir(cozucu, hedef, os.path.join(cal, v + ".log"))
        sure = time.time() - t0
        if rc != 0 or not os.path.isfile(os.path.join(od, "summary.json")):
            sonuc.append((v, "çıkış kodu", rc, "= 0", "KALDI"))
            ok = False
            continue
        sonuc.append((v, "çıkış kodu (süre %.1f s)" % sure, 0, "= 0", "GEÇTI"))
        yeni = json.load(open(os.path.join(od, "summary.json"), encoding="utf-8"))
        yak = bool(yeni.get("converged", False))
        sonuc.append((v, "converged (%s, %s iterasyon)" % (yeni.get("status"), yeni.get("iterations")),
                      1 if yak else 0, "= 1", "GEÇTI" if yak else "KALDI"))
        ok = ok and yak
        refyol = os.path.join(HERE, "referans", v + ".json")
        if not os.path.isfile(refyol):
            if ref_olustur:
                shutil.copyfile(os.path.join(od, "summary.json"), refyol)
                sonuc.append((v, "ilk referans yazıldı (önceki yok)", 0, "-", "BİLGİ"))
            else:
                sonuc.append((v, "referans yok: " + os.path.basename(refyol), float("nan"), "-", "KALDI"))
                ok = False
        else:
            ref = json.load(open(refyol, encoding="utf-8"))
            satirlar, _ = karsilastir(yeni, ref, cj)
            gec = degerlendir(v, satirlar, sonuc)
            if ref_olustur:
                fark_raporu(v, satirlar)
                if gec or zorla:
                    shutil.copyfile(os.path.join(od, "summary.json"), refyol)
                    sonuc.append((v, "referans yenilendi" + (" (--zorla)" if not gec else ""), 0, "-", "BİLGİ"))
                else:
                    sonuc.append((v, "referans YENİLENMEDİ (kural dışı fark)", float("nan"), "-", "KALDI"))
            elif not gec:
                fark_raporu(v, [r for r in satirlar if not r[7]], tumu=True)
            ok = ok and gec
        basarili.add(v)

    if HAVE_NP:
        isler = [("poiseuille", lambda d: olcut_poiseuille(d), ["poiseuille"]),
                 ("zigzag_poiseuille", lambda d: olcut_zigzag(d), ["zigzag_poiseuille", "zigzag100"]),
                 ("zigzag_rot30", lambda d: olcut_zigzag_rot(d), ["zigzag_rot30", "zigzag_rot30_100"]),
                 ("cavity", lambda d: olcut_cavity(d), ["cavity"]),
                 ("cavity128", lambda d: olcut_cavity128(d), ["cavity", "cavity128"]),
                 ("cavity_simplec", lambda d: olcut_cavity_simplec(d), ["cavity", "cavity_simplec"]),
                 ("conduction", lambda d: olcut_conduction(d, vakalar["conduction"]), ["conduction"]),
                 ("heated_channel", lambda d: olcut_heated(d, vakalar["heated_channel"]), ["heated_channel"]),
                 ("turb_channel_20", lambda d: olcut_turb_kanal(d, vakalar["turb_channel_20"]), ["turb_channel_20"]),
                 ("turb_channel_20_standard", lambda d: olcut_turb_kanal(d, vakalar["turb_channel_20_standard"]),
                  ["turb_channel_20_standard"])]
        for v, f, gerek in isler:
            if v not in kos:
                continue
            if not all(g in basarili for g in gerek):
                sonuc.append((v, "analitik ölçütler (vaka koşulamadı)", float("nan"), "-", "KALDI"))
                ok = False
                continue
            try:
                satirlar = f(cal)
            except Exception as ex:  # ölçüt hesaplanamadı = başarısızlık
                sonuc.append((v, "ölçüt hatası: %s" % ex, float("nan"), "-", "KALDI"))
                ok = False
                continue
            for (ad, val, esik, kip) in satirlar:
                if kip == "bilgi":
                    sonuc.append((v, ad, val, "-", "BİLGİ"))
                    continue
                if kip == "aralik":
                    g = esik[0] <= val <= esik[1]
                    et = "%.3g..%.3g" % esik
                else:
                    g = {"<=": val <= esik, "<": val < esik, ">=": val >= esik}[kip]
                    et = "%s %.3g" % (kip, esik)
                g = g and val == val   # NaN geçmez
                ok = ok and g
                sonuc.append((v, ad, val, et, "GEÇTI" if g else "KALDI"))
    else:
        for v in kos:
            sonuc.append((v, "analitik ölçütler (numpy yok)", float("nan"), "-", "ATLANDI"))

    print()
    tablo(sonuc)
    print("\nToplam süre: %.0f s%s" % (time.time() - t_bas, "  (--hizli)" if hizli else ""))
    print("GENEL: " + ("GEÇTI" if ok else "KALDI"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
