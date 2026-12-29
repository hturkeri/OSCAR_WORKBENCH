---
name: aj-a-reaktif-fgm-analiz-amac
description: "Reaktif (FGM) analiz: Amaç. Soğuk akışı kabul edilmiş vakada FGM yanma, sprey ve ışınımla reaktif çözümü çalıştırıp yakıt dengesini, alevin tutunmasını, karışımı ve spreyi incelemek gerektiğinde kullan."
---

# Reaktif (FGM) analiz — Amaç

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-reaktif-fgm-analiz-adimlar`, `aj-a-reaktif-fgm-analiz-kabul-olcutleri`, `aj-a-reaktif-fgm-analiz-sonucun-guvenilmez`, `aj-a-reaktif-fgm-analiz-sik-hatalar`, `aj-a-reaktif-fgm-analiz-fizik-hatirlatmasi`, `aj-a-reaktif-fgm-analiz-ornek-ornek-sayila`.

Alev var mı, nerede tutunuyor, birincil bölge ne kadar zengin, yakıt buharlaşıp yanıyor mu sorularını yanıtlamak. Çıkış
profili ve liner sıcaklığı ayrı skill'lerdedir (`cikis-profili-otdf`, `liner-sicakligi-cht`); onlar bu skill'in güvenilirlik
denetimini geçmiş kayıtla çalışır.

### Girdiler
- Soğuk akışı kabul edilmiş vaka (`soguk-akis-analizi`).
- FGM tablosu (yakıt ve basınca uygun), sprey tanımı (debi, damla çapı, koni açısı, yer), ateşleme/patch ayarı.
- Yakıt debisi ve T3: ister dosyası ya da `kurallar` → `calisma_sarti`.
