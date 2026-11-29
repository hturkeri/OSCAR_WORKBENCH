"""
Literatürden türetilmiş ön ayarlar.

ÖNEMLİ: Yayınlarda swirler'ların tam imalat ölçüleri genellikle verilmez. Aşağıdaki ön ayarlar,
yayımlanmış ölçek/açı/kanal sayısı/hava dağılımı/swirl sayısı hedeflerini sağlayacak şekilde
bu araçla YENİDEN KURGULANMIŞ yaklaşık geometrilerdir; orijinal donanımın kopyası değildir.
"""
from __future__ import annotations

from .params import Params, default_params

PRESETS = {
    "Varsayılan — CFM56 tipi CR swirl cup (laboratuvar ölçeği)": dict(
        _desc="Primer 8 / sekonder 12 düz kanat, karşı-dönüşlü, çan ağızlı venturi ve 45° flare. "
              "D_c ≈ 23 mm; GE/Penn State swirl injector ölçeğine (D_0 = 27 mm) yakın. "
              "Venturi L_d ≈ D_t/3 (SNECMA önerisi). Kanal girişleri aynı yükseklikte, plakalar girişle "
              "aynı hizada; hava girişi kenarları keskin (R_A = 0), iç akış ve kap/flare köşeleri "
              "yuvarlatılmış (R_B 1.0 / R_C 0.5 mm).",
    ),
    "ODTÜ RR-812 benzeri (D_h = 30 mm, kare kanal)": dict(
        _desc="Kıyıcı (2022) / Bay (2023) / Gencer vd. (2021): 8 primer + 12 sekonder kanal, "
              "hedef S_p ≈ 0.65, S_s ≈ 1.4, kütle ağırlıklı S ≈ 1.2, hava dağılımı 28/72, "
              "ṁ ≈ 12.9 g/s, 120×120 mm oda, 45° pah flare. Ölçüler hedeflere göre yeniden kurgulandı.",
        prim_type="slot", sec_type="slot", prim_n=8, sec_n=12, prim_angle=30.0, sec_angle=62.0,
        prim_r_in=7.5, prim_r_out=12.5, prim_b=4.5, prim_w=3.95, sec_r_in=17.5, sec_r_out=23.0, sec_b=8.0,
        sec_w=3.8, ven_r_in=7.0, ven_r_throat=6.5, ven_l_conv=4.0, ven_l_throat=2.0, ven_div_angle=20.0,
        ven_l_div=4.0, ven_wall_t=1.0, cup_r=15.0, cup_l=6.0, flare_angle=45.0, flare_l=3.0,
        ferrule_r=3.5, noz_r=3.0, op_dp=0.5, cfd_chamber_size=120.0, cfd_plenum_r=40.0,
        cfd_chamber_l=240.0, inlet_equal=False,
        req_mdot=12.9,  # isterler: yayındaki debi (Gencer vd. 2021; Bay 2023)
    ),
    "SNECMA US6035645 aralığı (primer 60°, sekonder 65°)": dict(
        _desc="Patent aralıkları: primer kanat 55–65°, sekonder 60–70° (radyale göre); "
              "venturi diverjan uzunluğu L = D_boğaz/3; primer/sekonder debi oranı ≈ 1.13.",
        prim_type="flat", sec_type="flat", prim_n=8, sec_n=10, prim_angle=60.0, sec_angle=65.0,
        prim_r_in=9.0, prim_r_out=14.0, prim_b=7.0, prim_t=0.8, sec_r_in=15.0, sec_r_out=20.0,
        sec_b=4.3, sec_t=0.8, ven_r_in=8.5, ven_r_throat=7.0, ven_l_conv=4.0, ven_l_throat=2.0,
        ven_div_angle=25.0, ven_l_div=4.667, cup_r=13.0, cup_l=5.0, flare_l=6.0, ferrule_r=4.0,
        noz_r=3.5, cfd_plenum_r=36.0, cfd_chamber_size=90.0, inlet_equal=False,
    ),
    "Wang D. vd. 2025 — çift radyal, venturisiz (8/12 kanal)": dict(
        _desc="İç swirler 8 kanal α = 40°, dış 12 kanal β = 45°; iç çıkış Ø16.04 mm, dış halka "
              "Ø16.44–23.55 mm; hava 40/60; Ø96 × 150 mm oda, P = 4 MPa. "
              "T3 yayında verilmediği için 700 K varsayılmıştır. Kanal kesitleri yeniden kurgulandı; "
              "geometrik S değerleri yayındaki (CFD profilinden) S değerlerinden farklıdır.",
        prim_type="slot", sec_type="slot", prim_n=8, sec_n=12, prim_angle=40.0, sec_angle=45.0,
        prim_r_in=8.5, prim_r_out=13.5, prim_b=6.0, prim_w=4.5, sec_r_in=15.0, sec_r_out=20.0,
        sec_b=7.5, sec_w=3.6, ven_r_in=8.02, ven_r_throat=8.02, ven_l_conv=0.0, ven_l_throat=8.0,
        ven_div_angle=0.0, ven_l_div=0.0, ven_wall_t=0.2, ven_lip_taper=0.0, cup_r=11.775,
        cup_l=8.0, flare_l=0.0, flare_fillet_r=0.0, ferrule_r=1.5, noz_r=1.0, noz_l_tip=0.5,
        op_p3=4000.0, op_t3=700.0,
        op_dp=3.0, cfd_chamber_shape="round", cfd_chamber_size=96.0, cfd_chamber_l=150.0,
        cfd_plenum_r=40.0, inlet_equal=False,
        # isterler: 4 MPa'daki ön boyutlandırma debisi; venturisiz tasarımda ayırıcı et 0.2 mm
        req_mdot=880.0, req_min_wall=0.2,
    ),
    "DLR basınçlı model yanma odası benzeri (Geigle vd. 2015) — 4 ikincil hava jeti": dict(
        _desc="Radial-radial çift swirler: merkez 8 kanal (w 4.2 × h 5.4 mm, α_m 40.5°), halka 12 kanal "
              "(w 3.2 × h 4.5 mm, α_m 38.6°); çıkışlar Ø12.3 ve Ø14.4–19.8 mm, kubbeyle aynı düzlemde. "
              "68×68×120 mm kare oda; 4 × Ø5 mm radyal ikincil hava jeti (her duvar ortasında bir), "
              "h = 80 mm, eksende buluşur; Q_oxi/Q_air = 0.4; 3 bar. Yayında hava akışları ayrı plenumlardan debi kontrolüyle "
              "beslenir (merkez/toplam 0.3); araçtaki tek-plenum ΔP tahmini bu oranları vermez — CFD'de "
              "yamalara yayındaki debileri verin. Kanal yarıçapları, dönüş yönü (yayında yok → eş-dönüşlü "
              "varsayıldı) ve ΔP yeniden kurgulandı; yakıt halkası modellenmedi.",
        prim_type="slot", sec_type="slot", prim_n=8, sec_n=12, prim_angle=40.5, sec_angle=38.6,
        prim_r_in=8.0, prim_r_out=13.0, prim_b=5.4, prim_w=4.2, prim_dir=1,
        sec_r_in=12.0, sec_r_out=17.0, sec_b=4.5, sec_w=3.2, sec_dir=1,
        ven_r_in=6.15, ven_r_throat=6.15, ven_l_conv=0.0, ven_l_throat=10.9, ven_div_angle=0.0,
        ven_l_div=0.0, ven_wall_t=1.05, ven_lip_taper=0.0, cup_r=9.9, cup_l=5.0, flare_l=0.0,
        flare_fillet_r=0.0, inj_mode="closed", noz_include=False, op_p3=300.0, op_t3=300.0, op_dp=0.35,
        cfd_chamber_shape="square", cfd_chamber_size=68.0, cfd_chamber_l=120.0, cfd_plenum_r=30.0,
        jet_enable=True, jet_feed="stub", liner_t=3.0, jet_stub_l=10.0,
        jet1_on=True, jet1_n=4, jet1_d=5.0, jet1_x=80.0, jet1_angle=90.0, jet2_on=False, inlet_equal=False,
        req_swirl_min=0.5,  # isterler: yayındaki geometri S_top ≈ 0.59 (CTRZ uyarısı ayrıca verilir)
    ),
}


def preset_names():
    return list(PRESETS.keys())


def preset_description(name: str) -> str:
    return PRESETS[name].get("_desc", "")


def get_preset(name: str) -> Params:
    p = default_params()
    for k, v in PRESETS[name].items():
        if not k.startswith("_"):
            p[k] = v
    return p
