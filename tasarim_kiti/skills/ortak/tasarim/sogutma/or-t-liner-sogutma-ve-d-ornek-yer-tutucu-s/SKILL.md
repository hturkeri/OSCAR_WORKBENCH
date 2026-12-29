---
name: or-t-liner-sogutma-ve-d-ornek-yer-tutucu-s
description: "Liner soğutma ve duvar sıcaklığı: Örnek (yer tutucu senaryo; sayı içermez). Liner metal sıcaklığını ışınım ve taşınım dengesiyle hesaplamak, soğutma türünü (film, efüzyon, ısıl bariyer kaplama, soğutmasız) ve soğutma havası oranını belirlemek gerektiğinde kullan."
---

# Liner soğutma ve duvar sıcaklığı — Örnek (yer tutucu senaryo; sayı içermez)

Mimari: ortak · Grup: tasarim / sogutma. Aynı konunun diğer parçaları: `or-t-liner-sogutma-ve-d-amac`, `or-t-liner-sogutma-ve-d-model-lefebvre-isi`, `or-t-liner-sogutma-ve-d-girdiler-si`, `or-t-liner-sogutma-ve-d-adimlar`, `or-t-liner-sogutma-ve-d-karar-sirasi`, `or-t-liner-sogutma-ve-d-hangi-sayi-hangi-a`, `or-t-liner-sogutma-ve-d-denetimler-tipik-d`, `or-t-liner-sogutma-ve-d-sik-yapilan-hatala`, `or-t-liner-sogutma-ve-d-fiziksel-yon-hatir`.

Durum: çıktı en yüksek metal sıcaklığının sınırı aştığını ve soğutma kesrinin tavana dayandığını söylüyor, en sıcak
istasyon birincil bölgede. Asistan: (1) `duvar` profilinden en sıcak istasyonun yerini okur, (2) ışınım baskın
olduğu için kaplama kalınlığı için `sweep` çalıştırır, (3) çıktıdaki metal sıcaklığı ve soğutma kesri değerlerini
tabloya yazar, (4) sınır hâlâ tutmuyorsa `cooling_type=effusion` ile yeniden çalıştırır, (5) seçtiği çözümü
gerekçesiyle `iterasyon_gunlugu.md`'ye yazar. Hiçbir sıcaklığı kendisi kestirmez.

### Kaynak ailesi
Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 8–9 (ısı aktarımı, duvar soğutma); Lefebvre (1984);
Mellor (1990). Depodaki karşılığı: `.claude/skills/liner-sogutma`.
