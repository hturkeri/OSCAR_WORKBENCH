---
name: aj-a-soguk-akis-analizi-sonucun-guvenilmez
description: "Soğuk akış analizi: Sonucun güvenilmez olduğunu gösteren işaretler. Yanmasız (soğuk) sektör çözümünü çalıştırıp hava debisi dağılımını, basınç kaybını, etkin Cd'yi, swirl sayısını, geri dolaşımı ve kubbe yapışmasını ölçmek ve reaktif aşamaya geçilip geçilmeyeceğine karar vermek gerektiğinde kullan."
---

# Soğuk akış analizi — Sonucun güvenilmez olduğunu gösteren işaretler

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-soguk-akis-analizi-amac`, `aj-a-soguk-akis-analizi-girdiler`, `aj-a-soguk-akis-analizi-adimlar`, `aj-a-soguk-akis-analizi-kabul-olcutleri`, `aj-a-soguk-akis-analizi-sik-hatalar`, `aj-a-soguk-akis-analizi-fizik-hatirlatmasi`, `aj-a-soguk-akis-analizi-ornek-ornek-sayila`.

- h13 `oturmuş` = false, ya da iki ardışık kayıt arasında paylar ve kayıp hâlâ değişiyor (`karsilastir`).
- h01 paylarının toplamı %100'e kapanmıyor (açıklık çift sayılmış ya da atlanmış olabilir).
- Kesit debisi swirler debisine eşit çıkmıyor (h03 kesiti yanlış yerde).
- Kayıt sprey başladıktan sonra alınmış: artık "soğuk" değildir.
