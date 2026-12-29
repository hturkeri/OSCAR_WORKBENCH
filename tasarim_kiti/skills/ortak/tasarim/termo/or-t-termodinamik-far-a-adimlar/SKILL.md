---
name: or-t-termodinamik-far-a-adimlar
description: "Termodinamik: FAR ve alev sıcaklığı: Adımlar. Stokiyometrik yakıt/hava oranı, T4'ten toplam FAR, eşdeğerlik oranı ve adyabatik (ayrışmalı ya da ayrışmasız) alev sıcaklığı gerektiğinde kullan."
---

# Termodinamik: FAR ve alev sıcaklığı — Adımlar

Mimari: ortak · Grup: tasarim / termo. Aynı konunun diğer parçaları: `or-t-termodinamik-far-a-amac`, `or-t-termodinamik-far-a-girdiler-si`, `or-t-termodinamik-far-a-hangi-sayi-hangi-a`, `or-t-termodinamik-far-a-denetimler`, `or-t-termodinamik-far-a-fiziksel-yon-hatir`, `or-t-termodinamik-far-a-ornek-girdiler-yer`.

1. `stokiyometrik_far(hc_orani)` → FAR_st.
2. `far_hesapla(T4_K, T3_K, verim)` → toplam FAR ve φ_toplam. Bu araç **ayrışmasız** enerji dengesi kullanır;
   fakir toplam karışımda ayrışmalı sonuçla fark küçüktür (kod belgesine göre 10 K'den az).
3. Bölgesel sıcaklık gerekiyorsa `alev_sicakligi(FAR, T3_K, verim, P3_Pa)`. φ yaklaşık 0,8'in üstündeyse ya da
   sıcaklık 2000 K'i geçiyorsa **mutlaka P3 ver** ve `T_denge_K` değerini kullan; `T_ayrismasiz_K` bu bölgede
   olduğundan yüksek çıkar.
4. Her tasarım dışı nokta için 2. adımı yinele (FAR noktadan noktaya değişir).
5. Sonuçları tabloya yaz: nokta, T3, T4, FAR, φ_toplam, kullanılan araç.
