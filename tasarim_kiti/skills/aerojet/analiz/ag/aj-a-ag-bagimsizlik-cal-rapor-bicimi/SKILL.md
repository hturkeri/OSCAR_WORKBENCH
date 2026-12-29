---
name: aj-a-ag-bagimsizlik-cal-rapor-bicimi
description: "Ağ bağımsızlık çalışması: Rapor biçimi. Coarse, medium ve fine ağlarda aynı kurulumla çözüm alıp izlenen büyüklükleri (basınç kaybı, delik debi dağılımı, çıkış sıcaklık profili, duvar sıcaklığı) Richardson ekstrapolasyonu ve GCI ile karşılaştırarak çalışma ağını seçer ve belgeleyen raporu üretir."
---

# Ağ bağımsızlık çalışması — Rapor biçimi

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-bagimsizlik-cal-amac`, `aj-a-ag-bagimsizlik-cal-izlenen-buyuklukle`, `aj-a-ag-bagimsizlik-cal-prosedur`, `aj-a-ag-bagimsizlik-cal-kontroller`, `aj-a-ag-bagimsizlik-cal-sik-yapilan-hatala`, `aj-a-ag-bagimsizlik-cal-ornek-sayilar-uydu`.

```
Ağ bağımsızlık çalışması — <vaka>, <tarih>
Kurulum: <çözücü, modeller, sınır koşulları>; BL: h1 <...>, N <...> (üç seviyede aynı)
| Seviye | hücre | r (bir önceki seviyeye) | non-ortho max | y+ %95 | yakınsama |
| Büyüklük | coarse | medium | fine | R | p | f_ext | GCI_medium % | GCI_fine % | karar |
Seçilen çalışma ağı: <seviye>  Gerekçe: ...
Sınırlamalar: <RANS/LES, yanmasız/yanmalı, tek çalışma noktası>
```
