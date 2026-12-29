---
name: aj-a-1d-cfd-karsilastir-kabul-olcutleri
description: "1D – CFD karşılaştırma ve kalibrasyon: Kabul ölçütleri. Güvenilir bir CFD sonucunu 1D ön tasarım tahminleriyle (delik debileri ve Cd, basınç kaybı, T4, pattern factor, duvar sıcaklığı, swirl) karşılaştırmak ve 1D modelin katsayılarını CFD'ye göre kalibre etmeyi önermek gerektiğinde kullan."
---

# 1D – CFD karşılaştırma ve kalibrasyon — Kabul ölçütleri

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-1d-cfd-karsilastir-amac`, `aj-a-1d-cfd-karsilastir-girdiler`, `aj-a-1d-cfd-karsilastir-adimlar`, `aj-a-1d-cfd-karsilastir-karsilastirmanin-g`, `aj-a-1d-cfd-karsilastir-kalibrasyondan-onc`, `aj-a-1d-cfd-karsilastir-sik-hatalar`, `aj-a-1d-cfd-karsilastir-fizik-hatirlatmasi`, `aj-a-1d-cfd-karsilastir-ornek-ornek-sayila`.

Bantlar proje seçimidir; isterde ya da `kurallar` çıktısında başka değer varsa o geçerlidir.
- Sıra debi payları: referans depoda hedef 1D'ye göre ±%5. Dışında kalan sıra Cd kalibrasyonuna girer.
- Toplam kütle: CFD payları %100'e, 1D payları %100'e kapanıyor.
- T4: 1D enerji dengesiyle küçük farkla uyumlu. Büyük fark kalibrasyon konusu değil, hata işaretidir.
- ΔP, PF, duvar sıcaklığı: fark ve yönü raporlanmış; korelasyonların "doğrulanmalı/yaklaşık" olduğu belirtilmiş.
