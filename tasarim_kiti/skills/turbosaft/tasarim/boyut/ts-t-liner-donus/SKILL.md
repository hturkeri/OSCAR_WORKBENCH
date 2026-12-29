---
name: ts-t-liner-donus
description: "Liner boyutu `run` ile, dönüş kanalı `reverse-flow` ile; iki aracın birlikte kullanımı."
---

# Turboşaft boyutlandırma: liner + dönüş kanalı

Mimari: turbosaft · Grup: tasarim / boyut.

0. Tek çağrıda: `yanma-hesap_ters_akis_tasarla` (m_hava_kg_s, P3_Pa, T3_K, T4_K, dP34_P3, Rc_bolu_Ht, Ht_bolu_H) liner + dönüş kanalını birlikte verir; yakıt Jet-A, zarf örnek isterden debiyle ölçeklenir (varsayımlar çıktıda). Aşağıdaki iki adım bunun açık hâlidir.
1. `run requirements/<ister>.json` → A_ref, H_liner, L_liner, hava dağılımı, delikler.
2. `reverse-flow --r_mean --H --L --H_t --R_c [--m_gas --T4 --P4]` → dönüş kanalı hacmi, sıcak yüzey, S/V, K ve ΔP.
3. Dönüş kaybını toplam ΔP bütçesinden düş; toplam sıcak yüzeyle soğutma havasını yeniden değerlendir.
- R_c/H_t küçükse iç duvarda ayrılma uyarısı gelir; alan oranı aralık dışındaysa uyarı gelir.
- K katsayısı yaklaşıktır (doğrulanmalı); dönüş kaybını CFD ile doğrula.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.