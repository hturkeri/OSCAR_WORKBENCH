---
name: or-t-swirler-ve-yakit-e-adimlar
description: "Swirler ve yakıt enjeksiyonu: Adımlar. Swirler boyutu ve swirl sayısını, enjektör sayısını ve yakıt enjektörü türünü (basınçlı, hava üflemeli, buharlaştırıcı, savurmalı) seçmek ve boyutlandırmak gerektiğinde kullan."
---

# Swirler ve yakıt enjeksiyonu — Adımlar

Mimari: ortak · Grup: tasarim / swirler. Aynı konunun diğer parçaları: `or-t-swirler-ve-yakit-e-amac`, `or-t-swirler-ve-yakit-e-girdiler-si`, `or-t-swirler-ve-yakit-e-hangi-sayi-hangi-a`, `or-t-swirler-ve-yakit-e-denetimler-tipik-d`, `or-t-swirler-ve-yakit-e-swirl-sayisi-geome`, `or-t-swirler-ve-yakit-e-sik-yapilan-hatala`, `or-t-swirler-ve-yakit-e-fiziksel-yon-hatir`, `or-t-swirler-ve-yakit-e-ornek-girdiler-yer`.

### A. Enjektör sayısı
1. Annular: çevresel aralık yaklaşık liner yüksekliği kadar olacak şekilde (`injector_spacing_over_H`, varsayılan 1,1).
   Sayı `python -m combustor run` çıktısındaki `n_enjektor` alanından gelir ya da kullanıcı verir (`n_injectors`).
2. Can: genellikle can başına bir enjektör.

### B. Swirler
3. `swirler_boyutu(m_swirler_kg_s, P3_Pa, T3_K, dP_Pa, kanat_acisi_deg, gobek_orani)`.
   Etkin alan = ṁ/√(2·ρ3·ΔP); geometrik halka alanı = etkin alan/(Cd·cos θ), Cd = 0,7;
   swirl sayısı S = (2/3)·[1−(D_g/D_d)³]/[1−(D_g/D_d)²]·tan θ.
4. S'yi denetle: belirgin geri akış için yaklaşık 0,6'nın üstü hedeflenir (**doğrulanmalı**).
5. Dış çapı liner yüksekliğiyle ve enjektörler arası aralıkla karşılaştır (çıktıda `D_dis_over_H`, `aralik_over_D`).
6. Araç yalnız **eksenel düz kanatlı** swirler hesaplar. Radyal ya da çift (ters dönüşlü) swirler için araç yok.

### C. Yakıt enjektörü türü
| Tür | Uygun olduğu yer | Dikkat |
|---|---|---|
| Basınçlı girdap (simplex) | dar debi aralığı, küçük motor | debi basınç farkının kareköküyle değişir; düşük debide atomizasyon kötü |
| Çift devreli (duplex) | geniş debi aralığı, aero motor | pilot + ana devre |
| Hava üflemeli (airblast, ön filmli) | yüksek basınç oranı, düşük is | düşük hava hızında (yol verme) zayıf; çoğu zaman pilot basınçlı devreyle birlikte |
| Buharlaştırıcı boru / çubuk | mikro turbojet, bazı eski motorlar | ısınmadan çalışmaz: ayrı yol verme sistemi gerekir |
| Savurmalı (slinger, dönen mil) | küçük turboşaft / turbojet, radyal-annular oda | atomizasyon mil devrine bağlı; düşük devirde kötü |
| Ön karışımlı gaz enjektörü | endüstriyel, kuru düşük NOx | geri tepme ve yanma dinamiği |

7. Türü seç, gerekçeyi yaz (debi aralığı, P3, yol verme, is, maliyet).
8. Akış sayısı ve SMD için araç çağır (aşağıda yeni araç önerileri). SMD, performans hesabının girdisidir
   (`fuel_SMD_m` ya da nokta bazında `SMD_m`).

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
