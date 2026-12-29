---
name: aj-a-ag-bagimsizlik-cal-sik-yapilan-hatala
description: "Ağ bağımsızlık çalışması: Sık yapılan hatalar. Coarse, medium ve fine ağlarda aynı kurulumla çözüm alıp izlenen büyüklükleri (basınç kaybı, delik debi dağılımı, çıkış sıcaklık profili, duvar sıcaklığı) Richardson ekstrapolasyonu ve GCI ile karşılaştırarak çalışma ağını seçer ve belgeleyen raporu üre"
---

# Ağ bağımsızlık çalışması — Sık yapılan hatalar

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-bagimsizlik-cal-amac`, `aj-a-ag-bagimsizlik-cal-izlenen-buyuklukle`, `aj-a-ag-bagimsizlik-cal-prosedur`, `aj-a-ag-bagimsizlik-cal-rapor-bicimi`, `aj-a-ag-bagimsizlik-cal-kontroller`, `aj-a-ag-bagimsizlik-cal-ornek-sayilar-uydu`.

- İki ağla "bağımsızlık" iddia etmek: mertebe ve GCI için üç seviye gerekir.
- Seviyeler arasında BL'yi de inceltmek ya da duvar modelini değiştirmek.
- Yalnız basınç kaybına bakmak: ΔP erken yakınsar; çıkış sıcaklık profili ve duvar sıcaklığı ağa daha duyarlıdır.
- Soğuk akışta yapılan bağımsızlığı yanmalı koşuya aynen taşımak: alev bölgesi çözünürlüğü ayrıca denetlenir.
- Yakınsamamış fine çözümü kullanmak.
- Hücre sayısı oranını uzunluk oranı sanmak (r, küp kökten gelir).
