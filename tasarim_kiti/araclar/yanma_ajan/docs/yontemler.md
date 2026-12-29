# Tasarım yöntemleri ve kaynaklar

Ayrıntılı literatür raporu (araştırma thread'i): https://claude.ai/artifact/G6W2fWCKqGAGokeVQBLgMt
Ana kaynak: A.H. Lefebvre & D.R. Ballal, *Gas Turbine Combustion*, 3. baskı, CRC Press, 2010 (aşağıda L&B).
Tüm sabitler `combustor/data/correlations.json` içinde; "dogrulanmali" olanlar test/CFD ile kalibre edilmelidir.

## 1. Termokimya (`thermo.py`)
- NASA 7 katsayılı polinomlar (GRI-Mech 3.0): N2, O2, Ar, CO2, H2O, CO, H2, OH, H, O, NO.
- Yakıt CH_y (Jet-A y≈1.92), LHV'den türetilen oluşum entalpisi.
- Kimyasal denge: element potansiyeli yöntemi (Newton), 11 tür. Doğrulama: kerosen/hava 300 K, 1 bar stokiyometrik ≈ 2275 K.
- T4 ↔ FAR: ayrışmasız enerji dengesi (fakir karışımda fark < 10 K).

## 2. Aero-termal ön boyutlandırma (`aero/sizing.py`) — L&B Bölüm 4–5, 7
- Aerodinamik: ΔP3-4/P3 = (R/2)(ṁ3√T3/(A_ref P3))² · (ΔP3-4/q_ref)
- Kimyasal: θ = P3^1.75 A_ref D_ref^0.75 exp(T3/b)/ṁ3, b = 245(1.39+ln φ) (φ<1), 170(2−ln φ) (φ≥1); θ ≥ 73·10⁶ (SI) ≈ %99 verim. Tüm çalışma noktalarında sağlanır (en kritik nokta yönetir).
- Referans hız üst sınırı (tasarım tercihi, varsayılan 15 m/s).
- Liner: A_L = k·A_ref (k≈0.65–0.72); bölgeler L_pz≈0.75 D_L, L_sz≈0.5 D_L, L_dz ≥ 1.5 D_L.
- Pattern factor: PF = 1 − exp[−1/(A·(L_L/D_L)·(ΔP_L/q_ref))], A≈0.07.

## 3. Delikler, swirler (`aero/holes.py`, `aero/network.py`)
- Kaddah Cd = 1.25(K−1)/[4K² − K(2−α)²]^0.5, K = 1 + ΔP_L/q_an, α = ṁ_h/ṁ_an.
- Jet nüfuzu (Norster): Y_max = 1.15 d_j √J sin θ, d_j = d√Cd.
- Karışım aralığı (Holdeman 1993): C = (S/H)√J; tek taraflı ≈2.5, karşılıklı hizalı ≈1.25.
- Swirl sayısı (Beer & Chigier): S = (2/3)[1−(D_h/D_s)³]/[1−(D_h/D_s)²] tan θ.
- Mevcut geometri: tüm açıklıklar aynı ΔP_L; ṁ_i ∝ Cd_i A_i; ΔP_L = (ṁ/ΣCdA)²/(2ρ3).

## 4. Duvar sıcaklığı (`aero/cooling.py`) — L&B Bölüm 9
- R1 + C1 = R2 + C2 = K12 (TBC + metal iletimi).
- R1 = 0.5σ(1+ε_w)ε_g T_g^1.5 (T_g^2.5 − T_w^2.5); ε_g = 1 − exp[−290 P L (q l_b)^0.5 T_g^−1.5] (P kPa), L = 336/H², l_b = 3.4 V/A.
- Film yarığı: η = 1.10 m^0.65 (μa/μg)^0.15 (x/s)^−0.2 (t/s)^−0.2 (0.5<m<1.3); 1.28 (...) (1.3<m<4); C1 = 0.069 (k/x) Re_x^0.7 (T_w,ad − T_w).
- Film yok: C1 = 0.020 (k/D_L^0.2)(ṁ/(A_L μ))^0.8 (T_g − T_w).
- Anülüs: C2 = 0.020 (k/D_an^0.2)(ṁ_an/(A_an μ))^0.8 (T_w2 − T3); R2 = Zσ(T_w2⁴ − T3⁴), Z = ε_wε_c/(ε_c+ε_w(1−ε_c)A_w/A_c).
- Efüzyon (basitleştirilmiş, KALİBRE EDİLMELİ): terleme benzetimi, sıcak taraf h·B/(e^B−1), B = F_b G c_p/h, delik içi ısı çekimi η_h G c_p (T_w − T3).

## 5. Emisyon, verim, stabilite (`aero/performance.py`)
- NOx: P3-T3 şiddet parametresi EI = 32 (P3/2965 kPa)^0.4 exp((T3−826)/194 + (6.29−100 WAR)/53.2) (kontrollerde kullanılır); Lefebvre (1984) 9·10⁻⁸ P^1.25 V_c e^{0.01 T_st}/(ṁ T_pz) (bilgi; örnekte ~3 kat yüksek).
- CO, UHC: Lefebvre (1984) korelasyonları; buharlaşma hacmi V_e = 0.55 ṁ_pz D0²/(ρ_pz λ_eff).
- Verim: 1 − η = (10.1 EI_CO + LHV·EI_UHC)/(1000 LHV).
- LBO (Ballal & Lefebvre): q_LBO = A'(f_pz/V_pz)(ṁ/(P3^1.3 e^{T3/300}))(D0²/(λ_eff LHV)); A' KALİBRE EDİLMELİ.
- ICAO LTO Dp (7/30/85/100 %, 26/4/2.2/0.7 dk).

## 6. Mekanik (`mech/structural.py`, `mech/materials.py`)
- Dış basınç burkulması: p_cr = 2.42E(t/D)^2.5/[(1−ν²)^0.75 (L/D − 0.45√(t/D))] (Windenburg–Trilling), uzun silindir 2E/(1−ν²)(t/D)³. Emniyet ≥ 3 (kusur hassasiyeti).
- Çember gerilmesi ΔP r/t; ısıl gerilme EαΔT/(2(1−ν)).
- Sürünme: Larson-Miller, C=20, 1000 h kopma tablosundan LMP–log σ enterpolasyonu.
- LCF: Muralidharan–Manson modifiye evrensel eğimler.
- Kasa: t = P_proof r/σ_allow, σ_allow = min(σy/1.5, σu/2.4); patlama oranı ≥ 3.
- Titreşim: Donnell–Mushtari basit mesnetli silindir; akustik boyuna kc/2L, çevresel nc/(2πr); ±%10 ayrım.

## 7. CAD / imalat kuralları (`mech/cad_rules.py`, `data/cad_rules.json`)
Delik köprüleri, delik–büküm mesafesi, eğik yüzey, büküm yarıçapı, anülüs/NGV boşlukları, ısıl uzama/kayma payı, sektör simetrisi. Eşikler şirket/imalatçı standardına göre güncellenmelidir.

## Diğer kaynaklar
- Kaddah, K.S., "Discharge coefficients and jet deflection angles for combustor liner air admission ports", Cranfield, 1964.
- Holdeman, J.D., Prog. Energy Combust. Sci. 19 (1993) 31–70.
- Lefebvre, A.H., "Fuel effects on gas turbine combustion—liner temperature, pattern factor and pollutant emissions", J. Aircraft 21 (1984).
- Ballal, D.R., Lefebvre, A.H., "Weak extinction limits of turbulent heterogeneous fuel/air mixtures", J. Eng. Power 102 (1980).
- Windenburg, D.F., Trilling, C., "Collapse by instability of thin cylindrical shells under external pressure", Trans. ASME 56 (1934).
- Muralidharan, U., Manson, S.S., "A modified universal slopes equation…", J. Eng. Mater. Technol. 110 (1988).
- Melconian, J.O., Modak, A.T., "Combustors design", in Sawyer's Gas Turbine Engineering Handbook (1985).
- Mellor, A.M. (ed.), *Design of Modern Turbine Combustors*, Academic Press, 1990.
