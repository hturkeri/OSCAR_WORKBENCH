---
name: aj-a-1d-cfd-karsilastir-amac
description: "1D – CFD karşılaştırma ve kalibrasyon: Amaç. Güvenilir bir CFD sonucunu 1D ön tasarım tahminleriyle (delik debileri ve Cd, basınç kaybı, T4, pattern factor, duvar sıcaklığı, swirl) karşılaştırmak ve 1D modelin katsayılarını CFD'ye göre kalibre etmeyi önermek gerektiğinde kullan."
---

# 1D – CFD karşılaştırma ve kalibrasyon — Amaç

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-1d-cfd-karsilastir-girdiler`, `aj-a-1d-cfd-karsilastir-adimlar`, `aj-a-1d-cfd-karsilastir-kabul-olcutleri`, `aj-a-1d-cfd-karsilastir-karsilastirmanin-g`, `aj-a-1d-cfd-karsilastir-kalibrasyondan-onc`, `aj-a-1d-cfd-karsilastir-sik-hatalar`, `aj-a-1d-cfd-karsilastir-fizik-hatirlatmasi`, `aj-a-1d-cfd-karsilastir-ornek-ornek-sayila`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

İki soruya yanıt vermek: (1) 1D model bu geometriyi ne kadar doğru tahmin etti? (2) Sonraki tasarım turunda 1D modeli
daha iyi yapmak için hangi katsayı, hangi kanıtla değişmeli? Kalibrasyon bir öneridir; katsayı dosyasını değiştirmek
kullanıcı onayı ister.
