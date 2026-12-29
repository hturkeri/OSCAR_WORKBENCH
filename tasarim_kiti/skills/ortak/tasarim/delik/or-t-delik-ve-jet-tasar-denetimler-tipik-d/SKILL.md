---
name: or-t-delik-ve-jet-tasar-denetimler-tipik-d
description: "Delik ve jet tasarımı: Denetimler (tipik; **doğrulanmalı**). Liner hava giriş deliklerinin boşaltma katsayısını, toplam alanını, sayısını, çapını, jet nüfuzunu ve karışım aralığını belirlemek ya da mevcut delik sıralarını değerlendirmek gerektiğinde kullan."
---

# Delik ve jet tasarımı — Denetimler (tipik; **doğrulanmalı**)

Mimari: ortak · Grup: tasarim / delik. Aynı konunun diğer parçaları: `or-t-delik-ve-jet-tasar-amac`, `or-t-delik-ve-jet-tasar-girdiler-si`, `or-t-delik-ve-jet-tasar-adimlar`, `or-t-delik-ve-jet-tasar-hangi-sayi-hangi-a`, `or-t-delik-ve-jet-tasar-sektor-periyodikli`, `or-t-delik-ve-jet-tasar-sik-yapilan-hatala`, `or-t-delik-ve-jet-tasar-fiziksel-yon-hatir`, `or-t-delik-ve-jet-tasar-ornek-girdiler-yer`.

| Büyüklük | Beklenen | Not |
|---|---|---|
| Cd, düz delik | yaklaşık 0,5–0,65 | K büyüdükçe 0,6 civarına yaklaşır |
| Cd, dalmış delik | daha yüksek | araç 0,95'te kırpar ve uyarı verir |
| K | > 1 | değilse korelasyon geçersiz; araç Cd = 0,6 varsayar ve uyarır |
| Birincil jet nüfuzu Y_max/(H/2), karşılıklı | ≈ 1 | fazlası jetlerin çarpışıp geri akışı bozması demek |
| Seyreltme S/H | Holdeman C sabitine uygun | az nüfuz: sıcak çekirdek; aşırı nüfuz: karşı duvara çarpma |
| En küçük delik çapı | imalat sınırı | `combustor/data/cad_rules.json` |
| ΔP_L/P3 (mevcut geometri) | hedefe yakın | toplam etkin alan büyürse düşer |
