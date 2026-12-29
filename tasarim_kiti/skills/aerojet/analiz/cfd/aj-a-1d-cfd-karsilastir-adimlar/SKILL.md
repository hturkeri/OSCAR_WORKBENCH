---
name: aj-a-1d-cfd-karsilastir-adimlar
description: "1D – CFD karşılaştırma ve kalibrasyon: Adımlar. Güvenilir bir CFD sonucunu 1D ön tasarım tahminleriyle (delik debileri ve Cd, basınç kaybı, T4, pattern factor, duvar sıcaklığı, swirl) karşılaştırmak ve 1D modelin katsayılarını CFD'ye göre kalibre etmeyi önermek gerektiğinde kullan."
---

# 1D – CFD karşılaştırma ve kalibrasyon — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-1d-cfd-karsilastir-amac`, `aj-a-1d-cfd-karsilastir-girdiler`, `aj-a-1d-cfd-karsilastir-kabul-olcutleri`, `aj-a-1d-cfd-karsilastir-karsilastirmanin-g`, `aj-a-1d-cfd-karsilastir-kalibrasyondan-onc`, `aj-a-1d-cfd-karsilastir-sik-hatalar`, `aj-a-1d-cfd-karsilastir-fizik-hatirlatmasi`, `aj-a-1d-cfd-karsilastir-ornek-ornek-sayila`.

1. **CFD güvenilir mi?** `ozet(kayit, "h13")`; reaktifse `ozet(kayit, "h16")` ve h09 `güvenilir`. Güvenilir olmayan kayıtla
   kalibrasyon yapılmaz.
2. **Aynı şeyi karşılaştırdığından emin ol.** Çalışma şartı aynı mı (`ozet` → `bilgi`); tanımlar aynı mı (statik/toplam
   kayıp, hangi istasyonlar arası; payların paydası giriş debisi mi tüpe giren debi mi; PF tanımı).
3. **CFD büyüklüklerini topla.**
   - Debi payları ve Cd: `ozet(soğuk, "h01")` ya da `hava_dagilimi(soğuk)`; sıra tablosu için `tani_ozeti(soğuk)`.
   - Basınç kaybı: `ozet(soğuk, "h02")` (ve reaktif kayıttan sıcak kayıp).
   - Swirl: `ozet(soğuk, "h03")` (CFD S ile geometrik S).
   - Jet nüfuzu: `ozet(kayit, "h10")` (ölçülen ile Lefebvre tahmini aynı çıktıda).
   - Çıkış: `ozet(reaktif, "h09")` (T4, T_maks, PF, profil katsayısı).
   - Duvar: `liner(reaktif)` (düzeyini belirt: korelasyon ya da CHT).
4. **1D değerlerini 1D aracından al.** Elle yeniden hesaplama. Referans depoda karşılaştırma tek komuttur:
   CFD sonuçları `cfd_results.json` dosyasına yazılır (`T4_mean_K`, `T_exit_max_K`, `dP34_P3`, `T_wall_max_K{dis,ic}`,
   `EI_NOx`) ve `python -m combustor compare-cfd runs/<ad>/tasarim.json cfd_results.json` çalıştırılır.
5. **Fark tablosu.** Büyüklük | 1D | CFD | fark | bağıl fark | kabul bandı | durum. Farkları araç çıktısından al; elle
   çıkarma yapma. Araç farkı vermiyorsa iki sayıyı yan yana yaz ve "fark hesaplanmadı" de.
6. **Farkı sınıflandır.**
   - *Katsayı farkı* (kalibre edilir): sıra Cd'leri, swirler etkin alanı/Cd'si, kayıp katsayıları, nüfuz sabiti.
   - *Model eksiği* (kalibre edilmez, not edilir): 1D'nin görmediği olaylar (jetin PZ'ye geri dönen payı, kubbeye yapışma,
     halkadaki hız dağılımı, geç yanma).
   - *CFD kuşkusu*: fark fiziksel olarak açıklanamıyorsa önce CFD kurulumunu ve tanımları yeniden denetle.
7. **Kalibrasyon önerisi.** Her öneri için: hangi katsayı, eski değer, CFD'den ölçülen değer, kaç kayda dayandığı,
   geçerlilik aralığı. Tek tura dayanan öneriyi "tek nokta" diye işaretle.
8. **Onay ve uygulama.** Kullanıcı onaylarsa katsayı 1D aracının ayarına yazılır, 1D yeniden çalıştırılır ve fark tablosu
   yenilenir. Onaysız katsayı dosyası değiştirilmez.
9. **Kapanış denetimi.** Kalibre edilmiş 1D, kalibrasyonda kullanılmayan bir büyüklüğü (ör. ΔP) daha iyi tahmin ediyor mu?
   Etmiyorsa kalibrasyon yalnız eğri uydurmadır; bunu yaz.

### Araçlar
`ozet`, `tani_ozeti`, `hava_dagilimi`, `liner`, `karsilastir`, `kurallar`; 1D tarafı için 1D boyutlandırma skill setinin
araçları (referans depoda `python -m combustor compare-cfd`).

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
