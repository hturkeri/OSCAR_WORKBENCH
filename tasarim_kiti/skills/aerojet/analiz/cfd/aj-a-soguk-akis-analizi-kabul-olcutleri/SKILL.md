---
name: aj-a-soguk-akis-analizi-kabul-olcutleri
description: "Soğuk akış analizi: Kabul ölçütleri. Yanmasız (soğuk) sektör çözümünü çalıştırıp hava debisi dağılımını, basınç kaybını, etkin Cd'yi, swirl sayısını, geri dolaşımı ve kubbe yapışmasını ölçmek ve reaktif aşamaya geçilip geçilmeyeceğine karar vermek gerektiğinde kullan."
---

# Soğuk akış analizi — Kabul ölçütleri

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-soguk-akis-analizi-amac`, `aj-a-soguk-akis-analizi-girdiler`, `aj-a-soguk-akis-analizi-adimlar`, `aj-a-soguk-akis-analizi-sonucun-guvenilmez`, `aj-a-soguk-akis-analizi-sik-hatalar`, `aj-a-soguk-akis-analizi-fizik-hatirlatmasi`, `aj-a-soguk-akis-analizi-ornek-ornek-sayila`.

Sayısal sınırlar `kurallar` aracından okunur; aşağıdakiler neye bakılacağını söyler.
- Kütle dengesi kapanıyor ve giriş basıncı oynamıyor (h13 `oturmuş` = true).
- Swirler ve bölge payları hedef aralığında; sıra payları 1D tahmine yakın (referans depoda hedef ±%5; sapma Cd
  kalibrasyonuna gider, bkz. `1d-cfd-karsilastirma-kalibrasyon`).
- Soğuk statik basınç kaybı üst sınırın altında.
- Swirler çıkışında merkez geri dolaşım var; eksendeki geri akış birincil bölge içinde kapanıyor.
- Swirler kanalına geri debi yok ya da hedefin altında (alevin kanala girme tehlikesi).
- Üst/alt ayna farkı küçük; swirler çıkış düzgünlüğü yüksek.
- Birincil jetler eksene ulaşıyor ama karşı duvara çarpmıyor (nüfuz/kanal oranı ve Holdeman C).
