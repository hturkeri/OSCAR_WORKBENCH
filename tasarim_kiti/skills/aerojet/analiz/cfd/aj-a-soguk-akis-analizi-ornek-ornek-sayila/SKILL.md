---
name: aj-a-soguk-akis-analizi-ornek-ornek-sayila
description: "Soğuk akış analizi: Örnek (ÖRNEK: sayılar uydurmadır). Yanmasız (soğuk) sektör çözümünü çalıştırıp hava debisi dağılımını, basınç kaybını, etkin Cd'yi, swirl sayısını, geri dolaşımı ve kubbe yapışmasını ölçmek ve reaktif aşamaya geçilip geçilmeyeceğine karar vermek gerektiğinde kullan."
---

# Soğuk akış analizi — Örnek (ÖRNEK: sayılar uydurmadır)

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-soguk-akis-analizi-amac`, `aj-a-soguk-akis-analizi-girdiler`, `aj-a-soguk-akis-analizi-adimlar`, `aj-a-soguk-akis-analizi-kabul-olcutleri`, `aj-a-soguk-akis-analizi-sonucun-guvenilmez`, `aj-a-soguk-akis-analizi-sik-hatalar`, `aj-a-soguk-akis-analizi-fizik-hatirlatmasi`.

`ozet("Tur 20 it500", "h13")` → oturmuş: true, kütle farkı %0,1.
`ozet(..., "h01")` → swirler %24, birincil %20, ikincil %23, seyreltme %25, son %8.
`ozet(..., "h02")` → statik kayıp %4,4. `ozet(..., "h05")` → eksende geri akış x = 1,5–42 mm, kanala geri debi 0 g/s.
Sonuç cümlesi: "Soğuk akış oturmuş. Swirler payı %24 (hedef aralığında), statik kayıp %4,4 (üst sınırın altında), merkez
geri dolaşım var ve kanala girmiyor. Reaktif aşamaya geçilebilir; birincil sıra payı 1D tahminden 3 puan düşük, Cd
kalibrasyonuna aktarılacak."
