---
name: aj-a-ag-bagimsizlik-cal-ornek-sayilar-uydu
description: "Ağ bağımsızlık çalışması: Örnek (sayılar uydurmadır, yalnız biçimi gösterir). Coarse, medium ve fine ağlarda aynı kurulumla çözüm alıp izlenen büyüklükleri (basınç kaybı, delik debi dağılımı, çıkış sıcaklık profili, duvar sıcaklığı) Richardson ekstrapolasyonu ve GCI ile karşılaştırarak çalışma ağını"
---

# Ağ bağımsızlık çalışması — Örnek (sayılar uydurmadır, yalnız biçimi gösterir)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-bagimsizlik-cal-amac`, `aj-a-ag-bagimsizlik-cal-izlenen-buyuklukle`, `aj-a-ag-bagimsizlik-cal-prosedur`, `aj-a-ag-bagimsizlik-cal-rapor-bicimi`, `aj-a-ag-bagimsizlik-cal-kontroller`, `aj-a-ag-bagimsizlik-cal-sik-yapilan-hatala`.

| Büyüklük | coarse (0.42 M) | medium (0.90 M) | fine (2.0 M) | Karar |
|---|---|---|---|---|
| ΔP/P [%] | 5.10 | 4.86 | 4.80 | medium-fine farkı %1.3 → kabul |
| Birincil sıra debi payı [%] | 21.4 | 20.3 | 20.0 | 0.3 puan → kabul |
| Pattern factor | 0.31 | 0.27 | 0.26 | 0.01 → kabul |
| En yüksek duvar sıcaklığı [K] | 1168 | 1141 | 1133 | 8 K → kabul |

Sonuç (örnek): çalışma ağı medium; R, p ve GCI sütunları betik çıktısından doldurulur.
