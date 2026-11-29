"""
Radial-radial swirler (swirl cup) parametre tanımları.

Tüm uzunluklar mm, açılar derece. Koordinat sistemi:
  +X = yanma odası ekseni (akış yönü), r = sqrt(y^2 + z^2).
  x = 0 düzlemi primer kanatların ön yüzü (ön plakanın arka yüzü).
Dönüş yönü: +1 = aşağı akımdan (yanma odasından) bakıldığında saat yönü tersi (CCW),
            -1 = saat yönü (CW). Literatürdeki tanımla aynıdır (Wang vd. 2007).

Kanat açısı α: kanat çıkışındaki (iç yarıçap) akış yönünün RADYAL doğrultuyla yaptığı açı.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple


@dataclass
class ParamSpec:
    key: str
    label: str
    group: str
    default: Any
    unit: str = ""
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    step: Optional[float] = None
    decimals: int = 2
    choices: Optional[Sequence[Tuple[Any, str]]] = None
    tip: str = ""

    @property
    def kind(self) -> str:
        if self.choices is not None:
            return "choice"
        if isinstance(self.default, bool):
            return "bool"
        if isinstance(self.default, int):
            return "int"
        return "float"


VANE_TYPES = [
    ("flat", "Düz kanat (sabit kalınlık)"),
    ("curved", "Kavisli kanat (dairesel/lineer açı)"),
    ("slot", "Dikdörtgen kanal (frezelenmiş)"),
    ("hole", "Dairesel delik (delinmiş jet)"),
]
ROT_DIRS = [(1, "+1  CCW (aşağı akımdan bakış)"), (-1, "−1  CW (aşağı akımdan bakış)")]

G_PRI = "Primer swirler"
G_SEC = "Sekonder swirler"
G_VEN = "Venturi"
G_BODY = "Gövde ve flare"
G_FIL = "Köşe yuvarlatmaları"
G_NOZ = "Yakıt nozulu"
G_OP = "Çalışma koşulları"
G_CFD = "CFD alanı / çıktı"
G_JET = "Yanma odası jetleri"
G_REQ = "İsterler"

GROUPS = [G_PRI, G_SEC, G_VEN, G_BODY, G_FIL, G_NOZ, G_OP, G_CFD, G_JET, G_REQ]

JET_FEEDS = [("stub", "Ayrı jet girişi (borucuk ucu inlet)"),
             ("annulus", "Annulus — plenumdan besleme (can)")]


def _stage_specs(prefix: str, group: str, d: dict) -> List[ParamSpec]:
    """Primer ve sekonder kademe için ortak parametre seti."""
    return [
        ParamSpec(f"{prefix}_type", "Kanat / kanal tipi", group, d["type"], choices=VANE_TYPES,
                  tip="Düz ve kavisli kanatlarda akış kanatlar arasındaki kama şekilli geçitlerden, "
                      "kanal/delik tipinde ise dolu bir halkaya açılmış kanallardan geçer. "
                      "ODTÜ çalışmalarında kare ve dairesel kanallar karşılaştırılmıştır (Gencer vd. 2021)."),
        ParamSpec(f"{prefix}_n", "Kanat / kanal sayısı N", group, d["n"], "", 3, 48, 1, 0,
                  tip="Literatür: primer 8; sekonder 10–16 (ODTÜ 8/10, 8/12, 8/16; GE swirl injector 8/10; "
                      "Wang D. vd. 2025: 8/12)."),
        ParamSpec(f"{prefix}_angle", "Çıkış açısı α (radyale göre)", group, d["angle"], "°", 0.0, 80.0, 1.0, 1,
                  tip="SNECMA US6035645: primer 55–65°, sekonder 60–70°. Wang D. vd. 2025: iç 25–40°, dış 30–45°. "
                      "Swirl sayısı geometrik olarak ~ sin α / A_boğaz ile artar; basınç kaybı da hızla artar."),
        ParamSpec(f"{prefix}_inlet_angle", "Giriş metal açısı (kavisli)", group, d["inlet_angle"], "°", -30.0, 80.0, 1.0, 1,
                  tip="Yalnızca kavisli kanat: kanat giriş (dış yarıçap) metal açısı. 0° = radyal giriş "
                      "(sıfır insidans). Açı, iç yarıçaptaki α değerine lineer olarak değişir."),
        ParamSpec(f"{prefix}_r_in", "Kanat iç yarıçapı R_i (çıkış)", group, d["r_in"], "mm", 0.5, 200.0, 0.1, 2,
                  tip="Kanat firar kenarı yarıçapı; swirl açısının tanımlandığı yer."),
        ParamSpec(f"{prefix}_r_out", "Kanat dış yarıçapı R_o (giriş)", group, d["r_out"], "mm", 1.0, 250.0, 0.1, 2),
        ParamSpec(f"{prefix}_b", "Kanat yüksekliği b (eksenel)", group, d["b"], "mm", 0.3, 100.0, 0.1, 2,
                  tip="Radyal kademenin eksenel genişliği (plakalar arası mesafe)."),
        ParamSpec(f"{prefix}_t", "Kanat kalınlığı t", group, d["t"], "mm", 0.1, 20.0, 0.05, 2,
                  tip="Düz/kavisli kanatlar için. Blokaj faktörü ψ = N·t / (2π·R_i·cos α) (Sheen vd. 1996)."),
        ParamSpec(f"{prefix}_w", "Kanal genişliği w (kanal tipi)", group, d["w"], "mm", 0.2, 50.0, 0.05, 2,
                  tip="Dikdörtgen kanal tipinde kanal genişliği; kanal yüksekliği = b."),
        ParamSpec(f"{prefix}_d", "Delik çapı d (delik tipi)", group, d["d"], "mm", 0.2, 50.0, 0.05, 2,
                  tip="Dairesel delik tipinde. Plakalara teğet olmaması için d ≤ b − 0.4 mm olmalı."),
        ParamSpec(f"{prefix}_dir", "Dönüş yönü", group, d["dir"], choices=ROT_DIRS,
                  tip="Primer ve sekonder ters yönde ise karşı-dönüşlü (CR), aynı yönde ise eş-dönüşlü (CO)."),
        ParamSpec(f"{prefix}_cd", "Boşaltma katsayısı C_d", group, d["cd"], "", 0.3, 1.0, 0.01, 3,
                  tip="Kademe boğaz alanına göre C_d. Tasarım ön-boyutlandırması içindir; CFD/test ile kalibre edin."),
    ]


SPECS: List[ParamSpec] = []
SPECS += _stage_specs("prim", G_PRI, dict(type="flat", n=8, angle=30.0, inlet_angle=0.0, r_in=7.0,
                                          r_out=12.0, b=3.5, t=1.2, w=2.5, d=3.0, dir=1, cd=0.75))
SPECS += _stage_specs("sec", G_SEC, dict(type="flat", n=12, angle=60.0, inlet_angle=0.0, r_in=14.0,
                                         r_out=19.0, b=6.0, t=1.0, w=2.5, d=4.0, dir=-1, cd=0.75))
SPECS += [
    ParamSpec("ven_r_in", "Giriş yarıçapı R_vg", G_VEN, 6.5, "mm", 0.5, 200, 0.1, 2,
              tip="Venturinin ayırıcı plakadaki giriş yarıçapı (≤ primer R_i)."),
    ParamSpec("ven_inlet_shape", "Konverjan profil", G_VEN, "ellipse",
              choices=[("ellipse", "Çeyrek elips (çan ağzı)"), ("cone", "Konik")],
              tip="Çeyrek elips, ayırıcı plaka yüzüne ve boğaza teğet giren yumuşak bir çan ağzı oluşturur."),
    ParamSpec("ven_l_conv", "Konverjan uzunluk L_k", G_VEN, 5.0, "mm", 0.0, 100, 0.1, 2),
    ParamSpec("ven_r_throat", "Boğaz yarıçapı R_t", G_VEN, 5.5, "mm", 0.3, 200, 0.1, 2,
              tip="Liu vd. 2025: boğaz Ø16 mm / çıkış Ø30 mm. Primer akışın hızlandığı ve yakıt filminin "
                  "venturi duvarına çarptığı bölge."),
    ParamSpec("ven_l_throat", "Boğaz düz uzunluğu", G_VEN, 2.5, "mm", 0.0, 100, 0.1, 2),
    ParamSpec("ven_div_angle", "Diverjan yarım-açı θ_d", G_VEN, 25.0, "°", 0.0, 60, 0.5, 1,
              tip="GE US11226101: ayrılma oluşturmayan konvansiyonel koni açısı önerilir."),
    ParamSpec("ven_l_div", "Diverjan uzunluk L_d", G_VEN, 3.7, "mm", 0.0, 100, 0.1, 2,
              tip="SNECMA US6035645: L_d = (0.3–0.4)·D_boğaz, tercihen D_boğaz/3."),
    ParamSpec("ven_wall_t", "Duvar kalınlığı (dış silindir)", G_VEN, 1.0, "mm", 0.2, 20, 0.05, 2,
              tip="Venturi dış yüzeyi silindiriktir: R_vd = max(R_vg, R_çıkış) + t."),
    ParamSpec("ven_lip_t", "Dudak kalınlığı", G_VEN, 0.5, "mm", 0.1, 20, 0.05, 2,
              tip="Venturi çıkış dudağı kalınlığı (≤ duvar kalınlığı). İnce dudak film kırılmasını iyileştirir."),
    ParamSpec("ven_lip_taper", "Dudak pah uzunluğu", G_VEN, 2.0, "mm", 0.0, 50, 0.1, 2,
              tip="Dış yüzeyin dudağa doğru incelme uzunluğu. 0 ise kademeli dudak."),

    ParamSpec("front_t", "Ön plaka kalınlığı", G_BODY, 2.0, "mm", 0.3, 30, 0.1, 2),
    ParamSpec("sep_t", "Ayırıcı plaka kalınlığı", G_BODY, 1.5, "mm", 0.3, 30, 0.1, 2,
              tip="Primer ve sekonder kademeleri ayıran, venturinin bağlı olduğu plaka."),
    ParamSpec("aft_t", "Arka plaka kalınlığı", G_BODY, 2.0, "mm", 0.3, 30, 0.1, 2),
    ParamSpec("rim", "Plaka kenar payı", G_BODY, 0.0, "mm", 0.0, 30, 0.1, 2,
              tip="Plakaların kanal giriş yarıçapından dışa taşma miktarı. 0 = plakalar kanal girişleriyle "
                  "aynı hizada (giriş yüzeyi kesintisiz silindir)."),
    ParamSpec("inlet_equal", "Kanal girişleri aynı yükseklikte", G_BODY, True,
              tip="Primer ve sekonder kanal girişleri aynı yarıçapta olur: R_giriş = max(R_o,p, R_o,s). "
                  "Plaka kenar payı 0 ise swirler dış yüzeyi tek bir silindirdir."),
    ParamSpec("inlet_equal_mode", "Eşit yükseklik yöntemi", G_BODY, "extend",
              choices=[("extend", "Kısa kademenin kanatları girişe kadar uzatılır"),
                       ("vaneless", "Kanatlar aynı kalır, önünde kanatsız giriş boşluğu")],
              tip="Uzatma: kısa kademenin kanat/kanal dış yarıçapı ortak giriş yarıçapına çıkar (çıkış R_i aynı, "
                  "swirl ve debi hesabı değişmez). Kanatsız boşluk: kanat halkası aynı kalır; plakalar ortak "
                  "yarıçapa uzar, arada kanatsız radyal giriş halkası oluşur."),
    ParamSpec("ferrule_r", "Ferrule (nozul yuvası) yarıçapı", G_BODY, 3.5, "mm", 0.0, 100, 0.1, 2,
              tip="Ön plakadaki nozul deliği. Akış hacminde bu delik nozulla kapalı kabul edilir."),
    ParamSpec("cup_r", "Kap iç yarıçapı R_c", G_BODY, 11.5, "mm", 0.5, 200, 0.1, 2,
              tip="Sekonder akışın venturi etrafından eksenel aktığı kanalın dış yarıçapı; "
                  "swirl cup çıkış yarıçapı. Literatür ölçekleri: D_0 = 27 mm (Wang vd. 2007), "
                  "D_h = 28–30 mm (ODTÜ)."),
    ParamSpec("cup_t", "Kap duvar kalınlığı", G_BODY, 1.5, "mm", 0.2, 30, 0.1, 2),
    ParamSpec("cup_l", "Kap uzunluğu (sek. kanat arkası → flare)", G_BODY, 4.0, "mm", 0.0, 100, 0.1, 2,
              tip="Sekonder kanat arka yüzünden flare başlangıcına eksenel mesafe (≥ arka plaka kalınlığı)."),
    ParamSpec("flare_angle", "Flare yarım-açısı θ_f", G_BODY, 45.0, "°", 1.0, 80, 0.5, 1,
              tip="CFM56 swirl cup: 45° ve 60° (Wang vd. 1995); ODTÜ: 27.5° ve 45° pah, 4 mm yuvarlatma "
                  "(Bay vd. GT2022); UC-RI2: 30.9–40.9° (Estefanos vd.)."),
    ParamSpec("flare_l", "Flare eksenel uzunluğu L_f", G_BODY, 6.0, "mm", 0.0, 100, 0.1, 2,
              tip="0 girilirse flare oluşturulmaz (düz çıkış)."),
    ParamSpec("flare_t", "Flare kalınlığı", G_BODY, 1.5, "mm", 0.2, 30, 0.1, 2),
    ParamSpec("flare_fillet_r", "Kap–flare geçiş yarıçapı R_f", G_BODY, 1.5, "mm", 0.0, 50, 0.1, 2,
              tip="Kap silindiri ile flare konisinin birleştiği akış tarafı köşesine teğet yuvarlatma. "
                  "0 = keskin köşe. Teğet uzunluğu R_f·tan(θ_f/2); kap düz uzunluğuna ve flare koni "
                  "uzunluğuna sığmalıdır. Flare uzunluğu 0 ise çıkış dudağını (90° köşe) yuvarlatır; "
                  "bu durumda R_f < kap duvar kalınlığı olmalıdır. Bay vd. GT2022: 4 mm yuvarlatılmış "
                  "flare (D_h = 30 mm)."),

    ParamSpec("fil_A", "A — Hava girişi kenarları R_A", G_FIL, 0.0, "mm", 0.0, 20, 0.05, 2,
              tip="Hava giriş silindiri üzerindeki tüm kenarlar: plakaların kanal tarafı kenarları (ön plaka arka "
                  "kenarı, ayırıcı plakanın iki kenarı, arka plaka ön kenarı) ve ön plakanın ön / arka plakanın "
                  "arka dış kenarı. Varsayılan 0 = keskin (kanal ve duvarlar köşeli). Değer girilirse tüm çevre "
                  "boyunca döndürülmüş yuvarlatma uygulanır; sığmazsa plaka kalınlığının ~%45'ine düşürülür."),
    ParamSpec("fil_B", "B — İç akış köşeleri R_B", G_FIL, 1.0, "mm", 0.0, 20, 0.05, 2,
              tip="Ayırıcı plaka–venturi dış duvarı birleşimi, venturi boğaz→diverjan geçişi (ve konik "
                  "konverjan köşeleri), arka plaka iç dudağı (sekonder havanın döndüğü kenar), flare çıkışının "
                  "iç kenarı. 0 = keskin."),
    ParamSpec("fil_C", "C — Kap / flare dış kenarları R_C", G_FIL, 0.5, "mm", 0.0, 20, 0.05, 2,
              tip="Arka plakadan sonraki dış (plenum tarafı) köşeler: kap ve flare dış köşeleri, flare dış ucu. "
                  "Plakaların dış kenarları R_A ile kontrol edilir; ferrule (nozul yuvası) kenarları keskin "
                  "bırakılır. 0 = keskin."),
    ParamSpec("fil_D", "D — Venturi dudağı R_D", G_FIL, 0.0, "mm", 0.0, 5, 0.05, 2,
              tip="Venturi çıkış dudağı ve dış pah köşeleri. Yakıt filminin koptuğu kenar olduğu için varsayılan "
                  "keskindir (0); dudak kalınlığı yarıçapı sınırlar."),
    ParamSpec("inj_mode", "Enjektör yuvası", G_NOZ, "open",
              choices=[("open", "Açık — ferrule deliği (nozul etrafında boşluk)"),
                       ("tight", "Sıkı geçme — delik = nozul çapı (boşluksuz)"),
                       ("closed", "Tamamen kapalı — delik ve nozul yok")],
              tip="Tamamen kapalı: ön plaka eksene kadar doludur, nozul modellenmez (yakıtsız/izotermal "
                  "deneyler için). Sıkı geçme: ferrule yarıçapı nozul yarıçapına eşitlenir. CFD alanında "
                  "ferrule boşluğu her durumda akışa kapalıdır."),
    ParamSpec("noz_include", "Nozul ucunu modelle", G_NOZ, True,
              tip="Basit silindirik nozul ucu; akış hacminden çıkarılır, ayrı katı olarak dışa aktarılır."),
    ParamSpec("noz_r", "Nozul ucu yarıçapı", G_NOZ, 3.0, "mm", 0.1, 100, 0.1, 2),
    ParamSpec("noz_l_tip", "Nozul ucu çıkıntısı (x>0)", G_NOZ, 1.0, "mm", 0.0, 100, 0.1, 2,
              tip="Nozul ucunun primer odacığa girme miktarı."),

    ParamSpec("op_p3", "Giriş basıncı P3", G_OP, 101.325, "kPa", 1.0, 10000, 1.0, 3),
    ParamSpec("op_t3", "Giriş sıcaklığı T3", G_OP, 300.0, "K", 150, 1200, 1.0, 1),
    ParamSpec("op_dp", "Swirler basınç düşümü ΔP/P3", G_OP, 4.0, "%", 0.1, 15, 0.1, 2,
              tip="Wang vd. 2007 LES: %4 (1 atm, 291 K); Liu vd. 2025: %3."),

    ParamSpec("cfd_plenum", "Giriş plenumu ekle", G_CFD, True,
              tip="Swirler'ı çevreleyen silindirik plenum (akış hacmine eklenir)."),
    ParamSpec("cfd_plenum_r", "Plenum yarıçapı", G_CFD, 30.0, "mm", 1, 1000, 1, 1),
    ParamSpec("cfd_plenum_l", "Plenum memba uzunluğu", G_CFD, 20.0, "mm", 1, 1000, 1, 1,
              tip="Ön plakanın önünde kalan plenum uzunluğu."),
    ParamSpec("cfd_chamber", "Yanma odası ekle", G_CFD, True),
    ParamSpec("cfd_chamber_shape", "Oda kesiti", G_CFD, "square",
              choices=[("square", "Kare"), ("round", "Dairesel")],
              tip="ODTÜ: 120×120 mm kare; Penn State/GE: 76.2 mm genişlik."),
    ParamSpec("cfd_chamber_size", "Oda kenarı / çapı", G_CFD, 80.0, "mm", 1, 2000, 1, 1),
    ParamSpec("cfd_chamber_l", "Oda uzunluğu", G_CFD, 150.0, "mm", 1, 5000, 1, 1),
    ParamSpec("mesh_lin", "Tesselasyon sapması (STL)", G_CFD, 0.03, "mm", 0.001, 5, 0.005, 3,
              tip="STL/ekran üçgenlemesi için doğrusal sapma."),
    ParamSpec("mesh_ang", "Tesselasyon açısı", G_CFD, 12.0, "°", 1, 60, 1, 1),
]


def _jet_row_specs(k: int, d: dict) -> List[ParamSpec]:
    name = "Primer" if k == 1 else "Seyreltme"
    pre = f"jet{k}_"
    return [
        ParamSpec(pre + "on", f"{k}. sıra ({name}) etkin", G_JET, d["on"]),
        ParamSpec(pre + "n", f"{k}. sıra delik sayısı N", G_JET, d["n"], "", 1, 64, 1, 0,
                  tip="Kare odada N, 4'ün katı olmalıdır: her duvara N/4 delik, duvar boyunca eşit aralıklı; "
                      "köşelere delik açılmaz. Holdeman vd. 1996 (silindirik "
                      "kanal): optimum karışım için n = π·√(2J)/C, C ≈ 2.5."),
        ParamSpec(pre + "d", f"{k}. sıra delik çapı d", G_JET, d["d"], "mm", 0.3, 60, 0.1, 2,
                  tip="Efektif jet çapı d_j = d·√C_d (Lefebvre & Ballal)."),
        ParamSpec(pre + "x", f"{k}. sıra eksenel konum (kubbeden)", G_JET, d["x"], "mm", 0.5, 2000, 1.0, 1,
                  tip="Kubbe = swirl cup çıkış düzlemi (oda başlangıcı). Tipik bölge uzunlukları: primer bölge "
                      "≈ (0.67–0.75)·D_L, ara bölge ≈ 0.5·D_L, seyreltme bölgesi ≈ (1.5–2)·D_L "
                      "(Lefebvre & Ballal; ISABE ders notu)."),
        ParamSpec(pre + "phase", f"{k}. sıra açısal konum φ₀", G_JET, d["phase"], "°", -180, 180, 1.0, 1,
                  tip="Yalnız dairesel oda: ilk deliğin +y ekseninden açısı. Sıraları şaşırtmalı yapmak için "
                      "180°/N kaydırın. Kare odada delikler her duvarda eşit aralıklıdır."),
        ParamSpec(pre + "angle", f"{k}. sıra jet açısı δ (eksene göre)", G_JET, d["angle"], "°", 20, 90, 1.0, 1,
                  tip="90° = duvara dik (radyal) jet; < 90° aşağı akım yönüne eğik jet. "
                      "Penetrasyon Y_max = 1.15·d_j·√J·sin δ (Norster; Lefebvre & Ballal)."),
    ]


SPECS += [
    ParamSpec("jet_enable", "Yanma odasına jet delikleri ekle", G_JET, False,
              tip="Yanma odası (liner) duvarına primer ve/veya seyreltme hava delikleri ekler. "
                  "Liner ayrı bir katı gövde olarak oluşturulur; CFD alanı delikleri içerir."),
    ParamSpec("jet_feed", "Besleme modeli", G_JET, "stub", choices=JET_FEEDS,
              tip="Borucuk: her delik liner dışına L_s kadar uzayan kısa bir boru; ucu 'inlet_jetK' yaması "
                  "(debi/hız sınır koşulu). Annulus: plenum yanma odasını saran gövdeye (casing) uzatılır; "
                  "delikler annulus havasıyla beslenir (gerçek can yanma odası topolojisi)."),
    ParamSpec("liner_t", "Liner et kalınlığı t_L", G_JET, 1.5, "mm", 0.2, 20, 0.1, 2,
              tip="Holdeman vd. 1996 deneylerinde ince delikler (t/d < 0.25) kullanılmıştır."),
    ParamSpec("jet_stub_l", "Borucuk uzunluğu L_s (liner dışından)", G_JET, 10.0, "mm", 0.5, 500, 0.5, 1,
              tip="Yalnız borucuk modu. Giriş yüzeyinin delikten uzakta olması için ~ (1–3)·d önerilir."),
    ParamSpec("jet_cd", "Delik boşaltma katsayısı C_d", G_JET, 0.62, "", 0.3, 1.0, 0.01, 3,
              tip="Düz (plain) delik ≈ 0.6–0.65, içe çekilmiş (plunged) ≈ 0.75–0.8. Annulus akışına bağlı "
                  "Kaddah bağıntısı Lefebvre & Ballal'da verilir."),
    ParamSpec("jet_tg", "Çapraz akış gaz sıcaklığı T_g (J için)", G_JET, 300.0, "K", 150, 2800, 10, 0,
              tip="J = ρ_j U_j² / (ρ_g U_g²) hesabında oda gazı yoğunluğu. İzotermal deney için T3; "
                  "yanmalı primer bölge için ~1800–2200 K."),
]
SPECS += _jet_row_specs(1, dict(on=True, n=4, d=5.0, x=40.0, phase=0.0, angle=90.0))
SPECS += _jet_row_specs(2, dict(on=False, n=8, d=6.0, x=100.0, phase=22.5, angle=90.0))


# --------------------------------------------------------------------------------------
# İsterler (geometrik zarf ve çalışma zarfı). Tasarım girdisi değil, tasarımın sağlaması gereken
# SINIRLARdır: design.evaluate_requirements() ölçülen değeri bu sınırlarla karşılaştırır; ihlal
# geometrik hata değil uyarıdır. Her isterin bir "etkin" anahtarı (…_on) vardır.
# Varsayılanlar varsayılan tasarımı (ön ayar 0) ve — presets.py'deki ister değerleriyle — tüm
# literatür ön ayarlarını sağlar.
# --------------------------------------------------------------------------------------
SPECS += [
    ParamSpec("req_max_od_on", "En büyük dış çap isteri etkin", G_REQ, True,
              tip="Geometrik zarf: swirler donanımının en büyük dış çapı (plakalar, kap, flare) yanma odası "
                  "kubbesindeki / kaportadaki montaj yuvasına sığmalıdır."),
    ParamSpec("req_max_od", "En büyük dış çap D_max ≤", G_REQ, 50.0, "mm", 1.0, 1000.0, 0.5, 2,
              tip="Ölçülen: 2·max(R_ön plaka, R_ayırıcı, R_arka plaka, R_kap dış, R_flare dış) — sonuçlardaki "
                  "'En büyük dış çap'. Plenum / yanma odası CFD gövdeleri dahil değildir."),
    ParamSpec("req_max_len_on", "En büyük eksenel uzunluk isteri etkin", G_REQ, True,
              tip="Geometrik zarf: ön plaka ön yüzünden flare ucuna (swirl cup çıkış düzlemi) eksenel uzunluk."),
    ParamSpec("req_max_len", "En büyük eksenel uzunluk L ≤", G_REQ, 30.0, "mm", 1.0, 1000.0, 0.5, 2,
              tip="Ölçülen: x_flare ucu − x_ön plaka ön yüzü (sonuçlardaki 'Toplam eksenel uzunluk')."),
    ParamSpec("req_min_dt_on", "En küçük venturi boğaz çapı isteri etkin", G_REQ, True,
              tip="Yakıt nozulu sprey konisinin venturi duvarına çarpmadan / tıkanmadan geçmesi ve primer "
                  "akış kesitinin korunması için alt sınır."),
    ParamSpec("req_min_dt", "En küçük venturi boğaz çapı D_t ≥", G_REQ, 10.0, "mm", 0.1, 500.0, 0.1, 2,
              tip="Ölçülen: 2·R_t (venturisiz tasarımda primer çıkış kanalının çapı)."),
    ParamSpec("req_min_wall_on", "En küçük cidar kalınlığı isteri etkin", G_REQ, True,
              tip="İmalat (talaşlı / L-PBF) ve dayanım için en ince yapısal et."),
    ParamSpec("req_min_wall", "En küçük cidar kalınlığı t_min ≥", G_REQ, 0.5, "mm", 0.01, 50.0, 0.05, 2,
              tip="Ölçülen: ön/ayırıcı/arka plaka, venturi duvarı, kap duvarı, flare kalınlığı, kap–flare "
                  "yuvarlatmasındaki et, kanat kalınlığı t (düz/kavisli) veya iç yarıçapta kanallar arası et "
                  "p·cos α − w (kanal) / p·cos α − d (delik), jetler etkinse liner et kalınlığı — en küçüğü. "
                  "Venturi dudağı bilerek ince bırakılan film kopma kenarı olduğu için dahil değildir."),
    ParamSpec("req_min_gap_on", "En küçük geçit genişliği isteri etkin", G_REQ, True,
              tip="Kanat / kanal geçidinin imalat (tel erozyon, freze) ve tıkanma açısından alt sınırı."),
    ParamSpec("req_min_gap", "En küçük geçit genişliği w_min ≥", G_REQ, 1.0, "mm", 0.01, 50.0, 0.05, 2,
              tip="Ölçülen: primer ve sekonder 'Geçit genişliği' değerlerinin küçüğü (düz/kavisli kanatta "
                  "p·cos α − t, kanalda w, delikte d)."),

    ParamSpec("req_mdot_on", "Tasarım hava debisi isteri etkin", G_REQ, True,
              tip="Çalışma zarfı: 'Çalışma koşulları' grubundaki P3, T3 ve ΔP/P3'te hesaplanan toplam swirler "
                  "debisi tasarım debisinin tolerans bandı içinde olmalıdır."),
    ParamSpec("req_mdot", "Tasarım hava debisi ṁ_tasarım", G_REQ, 21.0, "g/s", 0.001, 1.0e6, 0.1, 3,
              tip="Ölçülen: toplam debi ṁ = Σ C_d·A·√(2ρ3ΔP) (sonuçlardaki 'Toplam debi ṁ', g/s). "
                  "ODTÜ RR-812: 12.9 g/s (Gencer vd. 2021; Bay 2023)."),
    ParamSpec("req_mdot_tol", "Debi toleransı ±", G_REQ, 10.0, "%", 0.1, 100.0, 0.5, 1,
              tip="Kabul bandı ṁ_tasarım·(1 ± tol/100). Teknik resimdeki akış kontrolü ΣC_d·A ±%3'tür; ön "
                  "boyutlandırmada C_d belirsizliği nedeniyle daha geniş bant önerilir."),
    ParamSpec("req_dp_on", "En büyük basınç düşümü isteri etkin", G_REQ, True,
              tip="Çalışma zarfı: tasarım debisini geçirmek için gereken swirler basınç düşümü sınırı."),
    ParamSpec("req_dp_max", "En büyük basınç düşümü ΔP/P3 ≤", G_REQ, 5.0, "%", 0.01, 50.0, 0.1, 2,
              tip="Ölçülen: tasarım debisi isteri etkinse ΔP/P3 · (ṁ_tasarım / ṁ)² (ṁ ∝ √ΔP; tasarım debisi "
                  "için gereken ΔP), değilse çalışma koşullarındaki ΔP/P3. Tipik liner basınç kaybı %3–6 "
                  "(Wang vd. 2007: %4; Liu vd. 2025: %3)."),
    ParamSpec("req_swirl_on", "Geometrik swirl sayısı aralığı etkin", G_REQ, True,
              tip="Kütle ağırlıklı toplam geometrik swirl sayısı (Halpin) aralığı."),
    ParamSpec("req_swirl_min", "Swirl sayısı S_top ≥", G_REQ, 0.6, "", 0.0, 10.0, 0.05, 3,
              tip="S > 0.6: merkez geri dönüş bölgesi (CRZ) oluşur (Litvinov vd. 2020). ODTÜ: S_top ≈ 1.2."),
    ParamSpec("req_swirl_max", "Swirl sayısı S_top ≤", G_REQ, 2.0, "", 0.0, 10.0, 0.05, 3,
              tip="Aşırı swirl basınç kaybını ve flare'de çeper akışı (wall-jet) riskini artırır."),
    ParamSpec("req_split_on", "Primer hava payı aralığı etkin", G_REQ, True,
              tip="Primer kademe debisinin toplam swirler debisine oranı."),
    ParamSpec("req_split_min", "Primer hava payı ≥", G_REQ, 20.0, "%", 0.0, 100.0, 1.0, 1,
              tip="Literatür: %28 (Kıyıcı 2022), %40 (Wang D. 2025), %60 (IISc 2025)."),
    ParamSpec("req_split_max", "Primer hava payı ≤", G_REQ, 60.0, "%", 0.0, 100.0, 1.0, 1,
              tip="Ölçülen: ṁ_p / ṁ (sonuçlardaki 'Hava dağılımı primer / toplam'). Primer payı arttıkça "
                  "venturi içi swirl ve yakıt filmi atomizasyonu baskınlaşır."),
]

# İster etkinlik anahtarı → bağlı sınır parametreleri (parametre paneli devre dışı bırakır)
REQ_FLAGS = {
    "req_max_od_on": ["req_max_od"],
    "req_max_len_on": ["req_max_len"],
    "req_min_dt_on": ["req_min_dt"],
    "req_min_wall_on": ["req_min_wall"],
    "req_min_gap_on": ["req_min_gap"],
    "req_mdot_on": ["req_mdot", "req_mdot_tol"],
    "req_dp_on": ["req_dp_max"],
    "req_swirl_on": ["req_swirl_min", "req_swirl_max"],
    "req_split_on": ["req_split_min", "req_split_max"],
}
REQ_KEYS = [s.key for s in SPECS if s.group == G_REQ]

SPEC_BY_KEY = {s.key: s for s in SPECS}


class Params(dict):
    """Öznitelik erişimli parametre sözlüğü: p.prim_n == p['prim_n']."""

    def __getattr__(self, item):
        try:
            return self[item]
        except KeyError as exc:
            raise AttributeError(item) from exc

    def __setattr__(self, key, value):
        self[key] = value

    def copy(self) -> "Params":  # type: ignore[override]
        return Params(dict(self))


def default_params() -> Params:
    return Params({s.key: s.default for s in SPECS})


def coerce(values: dict) -> Params:
    """Eksik anahtarları varsayılanla doldurur, tipleri düzeltir."""
    p = default_params()
    for k, v in values.items():
        spec = SPEC_BY_KEY.get(k)
        if spec is None:
            continue
        if spec.kind == "bool":
            p[k] = bool(v)
        elif spec.kind == "int":
            p[k] = int(round(float(v)))
        elif spec.kind == "float":
            p[k] = float(v)
        else:
            valid = [c[0] for c in spec.choices]
            if v in valid:
                p[k] = v
            elif isinstance(v, (int, float)) and int(v) in valid:
                p[k] = int(v)
    return p


def save_json(path: str, params: dict, meta: Optional[dict] = None) -> None:
    data = {"format": "radial-radial-swirler/1", "units": {"length": "mm", "angle": "deg"},
            "params": dict(params)}
    if meta:
        data["meta"] = meta
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def load_json(path: str) -> Params:
    """Parametre dosyasını okur. İsterlerden önceki (eski) dosyalarda hiçbir 'req_' anahtarı yoktur: bu
    durumda varsayılan sınırlar başka bir tasarım için anlamsız olabileceğinden tüm isterler devre dışı
    açılır (sınır değerleri varsayılandır; kullanıcı etkinleştirebilir)."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    raw = data.get("params", data)
    p = coerce(raw)
    if not any(str(k).startswith("req_") for k in raw):
        for k in REQ_FLAGS:
            p[k] = False
    return p
