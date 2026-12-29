---
name: aj-a-1d-cfd-karsilastir-girdiler
description: "1D – CFD karşılaştırma ve kalibrasyon: Girdiler. Güvenilir bir CFD sonucunu 1D ön tasarım tahminleriyle (delik debileri ve Cd, basınç kaybı, T4, pattern factor, duvar sıcaklığı, swirl) karşılaştırmak ve 1D modelin katsayılarını CFD'ye göre kalibre etmeyi önermek gerektiğinde kullan."
---

# 1D – CFD karşılaştırma ve kalibrasyon — Girdiler

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-1d-cfd-karsilastir-amac`, `aj-a-1d-cfd-karsilastir-adimlar`, `aj-a-1d-cfd-karsilastir-kabul-olcutleri`, `aj-a-1d-cfd-karsilastir-karsilastirmanin-g`, `aj-a-1d-cfd-karsilastir-kalibrasyondan-onc`, `aj-a-1d-cfd-karsilastir-sik-hatalar`, `aj-a-1d-cfd-karsilastir-fizik-hatirlatmasi`, `aj-a-1d-cfd-karsilastir-ornek-ornek-sayila`.

- 1D sonuç: 1D boyutlandırma skill setinin ürettiği tasarım dosyası (sıra sıra debi ve pay, Cd varsayımları, ΔP, T4, PF,
  duvar sıcaklığı, swirl sayısı).
- CFD kayıtları: soğuk (debi, kayıp, Cd, swirl için) ve reaktif (T4, PF, duvar sıcaklığı için), ikisi de
  `yakinsama-ve-guvenilirlik` denetiminden geçmiş.
- İki tarafta aynı çalışma şartı (debi, T3, basınç, yakıt).
