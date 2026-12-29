---
name: or-t-hava-dagilimi-ve-b-girdiler-si
description: "Hava dağılımı ve bölgeler: Girdiler (SI). Toplam havayı birincil, ikincil, seyreltme bölgelerine ve soğutmaya paylaştırmak, bölge eşdeğerlik oranı hedeflerini ve kubbe/swirler payını seçmek gerektiğinde kullan."
---

# Hava dağılımı ve bölgeler — Girdiler (SI)

Mimari: ortak · Grup: tasarim / hava. Aynı konunun diğer parçaları: `or-t-hava-dagilimi-ve-b-amac`, `or-t-hava-dagilimi-ve-b-adimlar`, `or-t-hava-dagilimi-ve-b-hangi-sayi-hangi-a`, `or-t-hava-dagilimi-ve-b-denetimler-tipik-d`, `or-t-hava-dagilimi-ve-b-fiziksel-yon-hatir`, `or-t-hava-dagilimi-ve-b-ornek-girdiler-yer`.

| Girdi | Birim | Kaynak |
|---|---|---|
| Toplam FAR (tasarım noktası) | — | `far_hesapla` |
| φ_birincil hedefi | — | tasarım kararı (aşağıdaki tablo) |
| φ_ikincil hedefi (ikincil bölge sonunda kümülatif) | — | tasarım kararı |
| Soğutma kesri f_cool | — | ilk tahmin; `liner-sogutma-ve-duvar-sicakligi` ile yakınsar |
| Kubbe/swirler payı (birincil havanın kesri) | — | araç varsayılanı 0,5; ister varsayılanı 0,55 |

### φ hedefi seçimi (tipik; **doğrulanmalı**)
| Yaklaşım | φ_birincil | Not |
|---|---|---|
| Geleneksel difüzyon alevli | 0,9–1,1 | geniş kararlılık, yüksek NOx eğilimi |
| Zengin-söndür-fakir (RQL) | 1,2–1,6 | hızlı söndürme gerekir; is riski |
| Fakir ön karışımlı (endüstriyel, kuru düşük NOx) | 0,5–0,7 | düşük NOx; sönme ve dinamik riski |
| Mikro turbojet (buharlaştırıcı borulu) | motora özgü | ölçüm/CFD ile belirlenir |
İkincil bölge sonu için tipik hedef 0,6–0,8.
