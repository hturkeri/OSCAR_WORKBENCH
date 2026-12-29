---
name: or-t-referans-boyutland-adimlar
description: "Referans boyutlandırma (A_ref, D_ref, liner alanı, boy): Adımlar. Yanma odasının referans alanını (basınç kaybı, theta yüklemesi ve referans hız ölçütleriyle), kasa/liner alan paylaşımını ve liner boyunu belirlemek gerektiğinde kullan."
---

# Referans boyutlandırma (A_ref, D_ref, liner alanı, boy) — Adımlar

Mimari: ortak · Grup: tasarim / boyut. Aynı konunun diğer parçaları: `or-t-referans-boyutland-amac`, `or-t-referans-boyutland-girdiler-si`, `or-t-referans-boyutland-hangi-sayi-hangi-a`, `or-t-referans-boyutland-denetimler-ve-kabu`, `or-t-referans-boyutland-sik-yapilan-hatala`, `or-t-referans-boyutland-fiziksel-yon-hatir`, `or-t-referans-boyutland-ornek-girdiler-yer`.

1. **Aerodinamik alan:** `referans_alani(m_hava_kg_s, T3_K, P3_Pa, dP34_P3, PLF)`.
   Bağıntı: ΔP3-4/P3 = (R/2)·(ṁ√T3/(A_ref·P3))²·PLF.
2. **Referans boyut:** annular için D_ref = kasa halka yüksekliği (çap **değil**), can için kasa çapı.
   A_ref ile D_ref arasındaki geometri bağıntısı araçla çözülür (aşağıda yeni araç önerisi).
3. **Kimyasal ölçüt:** her çalışma noktası için `theta_parametresi(P3_Pa, A_ref_m2, D_ref_m, T3_K, m_hava_kg_s, phi_pz)`.
   θ = P3^1,75·A_ref·D_ref^0,75·exp(T3/b)/ṁ. En düşük θ veren nokta yönetir (çoğunlukla irtifa ya da rölanti).
   θ alt sınırın altındaysa A_ref büyütülür.
4. **Referans hız:** U_ref sınırı aşılıyorsa A_ref büyütülür.
5. **A_ref = üçünün en büyüğü.** Hangisinin yönettiğini raporla (`A_ref_yoneten`).
6. **Liner alanı:** A_L = k·A_ref; annular için liner yüksekliği H = k·D_ref.
7. **Bölge boyları** (liner yüksekliği ya da çapı cinsinden; `correlations.json: zone_lengths`): birincil ≈ 0,75,
   ikincil ≈ 0,5, seyreltme ≥ 1,5. PF hedefi daha uzun boy isterse o geçerlidir.
8. **PF denetimi:** `pattern_factor(L_bolu_D, dPL_bolu_qref, A)`.
9. Zarfla karşılaştır (dış/iç yarıçap, boy). Sığmıyorsa: izin verilen basınç kaybını artır, k'yi değiştir ya da
   PF hedefini kullanıcıyla yeniden görüş.
