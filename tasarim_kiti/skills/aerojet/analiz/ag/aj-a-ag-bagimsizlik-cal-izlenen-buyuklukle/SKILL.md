---
name: aj-a-ag-bagimsizlik-cal-izlenen-buyuklukle
description: "Ağ bağımsızlık çalışması: İzlenen büyüklükler ve tolerans (başlangıç değerleri, doğrulanmalı). Coarse, medium ve fine ağlarda aynı kurulumla çözüm alıp izlenen büyüklükleri (basınç kaybı, delik debi dağılımı, çıkış sıcaklık profili, duvar sıcaklığı) Richardson ekstrapolasyonu ve GCI ile karşılaştıra"
---

# Ağ bağımsızlık çalışması — İzlenen büyüklükler ve tolerans (başlangıç değerleri, doğrulanmalı)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-bagimsizlik-cal-amac`, `aj-a-ag-bagimsizlik-cal-prosedur`, `aj-a-ag-bagimsizlik-cal-rapor-bicimi`, `aj-a-ag-bagimsizlik-cal-kontroller`, `aj-a-ag-bagimsizlik-cal-sik-yapilan-hatala`, `aj-a-ag-bagimsizlik-cal-ornek-sayilar-uydu`.

| Büyüklük | Neden | Medium-fine farkı için kabul |
|---|---|---|
| Toplam basınç kaybı ΔP/P | çevrim isteri | ≤ %2 (bağıl) |
| Delik sıralarına debi dağılımı (sıra başına %) | hava dağılımı, 1D ile kıyas | sıra başına ≤ 1 puan |
| Swirler debisi ve etkin alan | birincil bölge stokiyometrisi | ≤ %2 |
| Çıkış sıcaklık profili: pattern factor, radyal profil | türbin ömrü | PF farkı ≤ 0.02 (mutlak) |
| En yüksek ve ortalama liner duvar sıcaklığı | soğutma tasarımı | ≤ 20 K |
| Geri akış bölgesi uzunluğu / jet nüfuz derinliği | alev tutunması | ≤ %5 |
| Yanma verimi / çıkış CO (yanmalı koşuda) | emisyon | eğilim aynı; fark raporlanır |

Tek bir yerel nokta değeri yerine integral ya da alan ortalaması büyüklük seç; nokta değerleri gürültülüdür.
