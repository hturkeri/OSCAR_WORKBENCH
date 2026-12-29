---
name: aj-a-1d-cfd-karsilastir-ornek-ornek-sayila
description: "1D – CFD karşılaştırma ve kalibrasyon: Örnek (ÖRNEK: sayılar uydurmadır). Güvenilir bir CFD sonucunu 1D ön tasarım tahminleriyle (delik debileri ve Cd, basınç kaybı, T4, pattern factor, duvar sıcaklığı, swirl) karşılaştırmak ve 1D modelin katsayılarını CFD'ye göre kalibre etmeyi önermek gerektiğinde"
---

# 1D – CFD karşılaştırma ve kalibrasyon — Örnek (ÖRNEK: sayılar uydurmadır)

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-1d-cfd-karsilastir-amac`, `aj-a-1d-cfd-karsilastir-girdiler`, `aj-a-1d-cfd-karsilastir-adimlar`, `aj-a-1d-cfd-karsilastir-kabul-olcutleri`, `aj-a-1d-cfd-karsilastir-karsilastirmanin-g`, `aj-a-1d-cfd-karsilastir-kalibrasyondan-onc`, `aj-a-1d-cfd-karsilastir-sik-hatalar`, `aj-a-1d-cfd-karsilastir-fizik-hatirlatmasi`.

| Büyüklük | 1D | CFD | Durum |
|---|---|---|---|
| Swirler payı | %25 | %22 (h01) | bant dışı → swirler etkin Cd'si |
| Birincil dış sıra Cd | 0,60 | 0,54 (h01) | bant dışı → Cd kalibrasyonu |
| Soğuk statik ΔP | %4,6 | %4,4 (h02) | bant içi |
| T4 | 1185 K | 1180 K (h09) | uyumlu |
| PF | 0,28 | 0,44 (h09) | model eksiği: jetler arası boşluk 1D'de yok |

Yanıt: "CFD kaydı güvenilir. İki katsayı kalibrasyon adayı: swirler etkin Cd'si ve birincil dış sıra Cd'si (tek tura
dayanıyor, 'tek nokta'). PF farkı katsayıyla kapatılacak bir fark değil; 1D model jetler arası sıcak şeridi görmüyor.
Bu iki katsayıyı 1D aracına yazmamı onaylıyor musunuz?"
