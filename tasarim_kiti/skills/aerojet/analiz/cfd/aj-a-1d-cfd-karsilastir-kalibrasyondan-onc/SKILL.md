---
name: aj-a-1d-cfd-karsilastir-kalibrasyondan-onc
description: "1D – CFD karşılaştırma ve kalibrasyon: Kalibrasyondan önce <!-- kit-ek-2026-12 -->. Güvenilir bir CFD sonucunu 1D ön tasarım tahminleriyle (delik debileri ve Cd, basınç kaybı, T4, pattern factor, duvar sıcaklığı, swirl) karşılaştırmak ve 1D modelin katsayılarını CFD'ye göre kalibre etmeyi önermek ge"
---

# 1D – CFD karşılaştırma ve kalibrasyon — Kalibrasyondan önce <!-- kit-ek-2026-12 -->

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-1d-cfd-karsilastir-amac`, `aj-a-1d-cfd-karsilastir-girdiler`, `aj-a-1d-cfd-karsilastir-adimlar`, `aj-a-1d-cfd-karsilastir-kabul-olcutleri`, `aj-a-1d-cfd-karsilastir-karsilastirmanin-g`, `aj-a-1d-cfd-karsilastir-sik-hatalar`, `aj-a-1d-cfd-karsilastir-fizik-hatirlatmasi`, `aj-a-1d-cfd-karsilastir-ornek-ornek-sayila`.

1. CFD güvenilir mi: ağ bağımsızlığı (en az iki–üç seviye; yalnız orta ağ yetmez), kütle ve yakıt dengesi, oturma.
   Güvenilmez CFD ile sabit değiştirilmez.
2. Sapmayı sıra bazında çıkar (her sıra için etkin alan/Cd), tek noktalı kalibrasyonun riskini yaz: Cd çalışma
   noktasına ve anülüs akışına bağlıdır.
3. `correlations.json` değişikliği yalnız öğrenci onayıyla yapılır; önerilen değer, dayanak ve etkilenecek sonuçlar
   önce gösterilir. Onaydan sonra değişiklik kayda geçer ("kalibre edildi — dayanak: <koşu>") ve testler çalıştırılır.
4. Teslim edilmiş raporlar geriye dönük değiştirilmez; yeni tarihli ek/düzeltme raporu hazırlanır.
5. Debi sapmasının tasarım anlamını da yaz (ör. seyreltme fazla, birincil az → PZ beklenenden zengin; PF, duman ve
   duvar sıcaklığı etkisi).
