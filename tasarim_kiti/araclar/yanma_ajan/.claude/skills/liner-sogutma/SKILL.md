---
name: liner-sogutma
description: Liner duvar sıcaklığı ve soğutma tasarımı (film yarığı, efüzyon, TBC, soğutmasız/jet) — Lefebvre ışınım+taşınım dengesi. Metal sıcaklığı yüksek, soğutma havası tavanda, TBC/efüzyon kararı gibi durumlarda kullan.
---
# Liner soğutma

Kod: `combustor/aero/cooling.py`. Model: her istasyonda R1 + C1 = q = iletim (TBC + metal) = R2 + C2.
- `cooling_type`: `film_slot` (Lefebvre yarık film korelasyonu, 0.5<m<4), `effusion` (terleme benzetimi; kalibrasyon `effusion_Fb`, `effusion_eta_hole`, `effusion_h_aug`), `none` (film yok, mevcut geometri analizi).
- Işınım: ε_g = 1 − exp(−290 P L (q l_b)^0.5 T_g^−1.5), L = 336/H² (H yakıt hidrojen kütle %); alev sıcaklığı kimyasal dengeden (ayrışmalı).
- Sentez modunda soğutma oranı, T_metal_max = limit − 15 K olacak şekilde ikiye bölme ile bulunur.

## Karar sırası
1. Işınım baskınsa (birincil bölge, yüksek P3): φ_pz düşür, TBC ekle (`tbc_thickness_m` 0.2–0.4 mm, `materials.tbc`).
2. Film yarığı ile hedef tutmuyorsa: `slot_pitch_m` küçült (x/s ≤ ~15), sonra `cooling_type=effusion`.
3. Üfleme oranı 4'ü aşıyorsa korelasyon dışı: `slot_height_m` büyüt.
4. Sonuçları CFD duvar sıcaklığıyla kıyasla ve efüzyon/film sabitlerini kalibre et (kullanıcı onayıyla).
