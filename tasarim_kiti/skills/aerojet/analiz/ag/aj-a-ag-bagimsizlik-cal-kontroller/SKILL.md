---
name: aj-a-ag-bagimsizlik-cal-kontroller
description: "Ağ bağımsızlık çalışması: Kontroller. Coarse, medium ve fine ağlarda aynı kurulumla çözüm alıp izlenen büyüklükleri (basınç kaybı, delik debi dağılımı, çıkış sıcaklık profili, duvar sıcaklığı) Richardson ekstrapolasyonu ve GCI ile karşılaştırarak çalışma ağını seçer ve belgeleyen raporu üretir."
---

# Ağ bağımsızlık çalışması — Kontroller

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-bagimsizlik-cal-amac`, `aj-a-ag-bagimsizlik-cal-izlenen-buyuklukle`, `aj-a-ag-bagimsizlik-cal-prosedur`, `aj-a-ag-bagimsizlik-cal-rapor-bicimi`, `aj-a-ag-bagimsizlik-cal-sik-yapilan-hatala`, `aj-a-ag-bagimsizlik-cal-ornek-sayilar-uydu`.

- Üç seviyede sınır koşulları ve model ayarları bayt bayt aynı mı?
- Fark ağdan mı yakınsamadan mı? (Bir seviyede iterasyon sayısını artırıp büyüklük değişiyor mu?)
- r ≥ 1.3 mü? Daha küçük oranla GCI anlamsızlaşır.
- Seçilen ağla yapılan sonraki tasarım revizyonlarında aynı boyut kuralı korunuyor mu? Geometri önemli ölçüde
  değişirse (yeni delik sırası, farklı swirler) çalışma en az medium-fine çifti için yinelenir.

### Onay gerektiren adımlar
- Fine ağın üretimi ve fine çözümün başlatılması (en pahalı adımlar).
- Dördüncü seviye eklemek.
- Toleransları değiştirmek ya da bir büyüklüğü karşılaştırmadan çıkarmak.
