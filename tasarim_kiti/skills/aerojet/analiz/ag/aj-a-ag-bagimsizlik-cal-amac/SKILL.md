---
name: aj-a-ag-bagimsizlik-cal-amac
description: "Ağ bağımsızlık çalışması: Amaç. Coarse, medium ve fine ağlarda aynı kurulumla çözüm alıp izlenen büyüklükleri (basınç kaybı, delik debi dağılımı, çıkış sıcaklık profili, duvar sıcaklığı) Richardson ekstrapolasyonu ve GCI ile karşılaştırarak çalışma ağını seçer ve belgeleyen raporu üretir."
---

# Ağ bağımsızlık çalışması — Amaç

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-bagimsizlik-cal-izlenen-buyuklukle`, `aj-a-ag-bagimsizlik-cal-prosedur`, `aj-a-ag-bagimsizlik-cal-rapor-bicimi`, `aj-a-ag-bagimsizlik-cal-kontroller`, `aj-a-ag-bagimsizlik-cal-sik-yapilan-hatala`, `aj-a-ag-bagimsizlik-cal-ornek-sayilar-uydu`.

Tasarım kararlarında kullanılan sonuçların ağ çözünürlüğüne değil fiziğe bağlı olduğunu göstermek ve en ucuz
yeterli seviyeyi seçmek.

### Girdiler
- Üç kabul edilmiş ağ (`coarse-medium-fine-seviyeleri` + `ag-kalite-kabul`), hücre sayıları.
- Üç seviyede aynı çözücü kurulumu (modeller, sınır koşulları, şemalar, yakınsama ölçütü).
- İzlenecek büyüklükler ve toleranslar (aşağıdaki tablo).
