---
name: or-t-hava-dagilimi-ve-b-denetimler-tipik-d
description: "Hava dağılımı ve bölgeler: Denetimler (tipik; **doğrulanmalı**). Toplam havayı birincil, ikincil, seyreltme bölgelerine ve soğutmaya paylaştırmak, bölge eşdeğerlik oranı hedeflerini ve kubbe/swirler payını seçmek gerektiğinde kullan."
---

# Hava dağılımı ve bölgeler — Denetimler (tipik; **doğrulanmalı**)

Mimari: ortak · Grup: tasarim / hava. Aynı konunun diğer parçaları: `or-t-hava-dagilimi-ve-b-amac`, `or-t-hava-dagilimi-ve-b-girdiler-si`, `or-t-hava-dagilimi-ve-b-adimlar`, `or-t-hava-dagilimi-ve-b-hangi-sayi-hangi-a`, `or-t-hava-dagilimi-ve-b-fiziksel-yon-hatir`, `or-t-hava-dagilimi-ve-b-ornek-girdiler-yer`.

| Büyüklük | Beklenen |
|---|---|
| Kesirler toplamı | 1 (araç bunu sağlar) |
| f_dz | ≥ 0,05; iyi bir profil için genellikle 0,2–0,4 |
| f_cool | film soğutmada 0,2–0,4; efüzyonda daha düşük; mikro turbojette çoğu zaman ayrı soğutma yok |
| φ_pz, rölanti | sönme payı için `performans-ve-emisyon` ile denetle |
| φ_pz, en yüksek güç | is ve duvar ışınımı açısından aşırı zengin olmamalı |

### Sık yapılan hatalar
- Soğutma havasını birincil bölge stokiyometrisine katmak.
- φ_ikincil'i ikincil bölgenin yerel değeri sanmak: araçta **kümülatif** değerdir (birincil + ikincil hava).
- Swirler havasını artırıp birincil delikleri aynı bırakmak: toplam birincil hava artar.
- Yalnız tasarım noktasına göre φ seçmek.
