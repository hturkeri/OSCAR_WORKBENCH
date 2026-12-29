---
name: aj-a-soguk-akis-analizi-girdiler
description: "Soğuk akış analizi: Girdiler. Yanmasız (soğuk) sektör çözümünü çalıştırıp hava debisi dağılımını, basınç kaybını, etkin Cd'yi, swirl sayısını, geri dolaşımı ve kubbe yapışmasını ölçmek ve reaktif aşamaya geçilip geçilmeyeceğine karar vermek gerektiğinde kullan."
---

# Soğuk akış analizi — Girdiler

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-soguk-akis-analizi-amac`, `aj-a-soguk-akis-analizi-adimlar`, `aj-a-soguk-akis-analizi-kabul-olcutleri`, `aj-a-soguk-akis-analizi-sonucun-guvenilmez`, `aj-a-soguk-akis-analizi-sik-hatalar`, `aj-a-soguk-akis-analizi-fizik-hatirlatmasi`, `aj-a-soguk-akis-analizi-ornek-ornek-sayila`.

- `cfd-vaka-kurulumu` ile kurulmuş ve `check_case` geçmiş vaka (yanma ve sprey kapalı ya da sprey başlangıcı ileri bir
  iterasyona ayarlı).
- Hedefler: `kurallar` aracının "hedef" bölümü (ör. swirler payı aralığı, soğuk statik kayıp üst sınırı). Hedefin zorunlu
  kural mı yoksa çalışma hedefi mi olduğunu aynı çıktıdan oku.
- 1D tahmin: sıra sıra beklenen debi payları ve ΔP (varsa).
