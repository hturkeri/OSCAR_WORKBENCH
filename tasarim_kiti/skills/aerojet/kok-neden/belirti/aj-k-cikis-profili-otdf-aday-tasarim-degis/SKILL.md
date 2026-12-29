---
name: aj-k-cikis-profili-otdf-aday-tasarim-degis
description: "Çıkış profili: OTDF, RTDF, sıcak paket: Aday tasarım değişiklikleri. Çıkış sıcaklık profili isterleri (OTDF/pattern factor, RTDF, sıcak nokta) sağlanmadığında sıcak paketi geriye izleyerek nedenini (seyreltme nüfuzu, jet arası boşluk, dış/iç dengesizlik, duvar boyunca sıcak gaz, geç yanma) bulur ve "
---

# Çıkış profili: OTDF, RTDF, sıcak paket — Aday tasarım değişiklikleri

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-cikis-profili-otdf-belirti-tanimi`, `aj-k-cikis-profili-otdf-kanit-tablosu`, `aj-k-cikis-profili-otdf-fiziksel-mekanizma`, `aj-k-cikis-profili-otdf-sik-akil-yurutme-h`, `aj-k-cikis-profili-otdf-kisa-ornek-ogretic`.

| Değişiklik | Beklenen yön | Yan etki / ödünleşim | Hangi nedende |
|---|---|---|---|
| Seyreltme deliklerini aynı toplam alanla azalt + büyüt | nüfuz ↑, merkez soğur, OTDF ↓ | jet arası boşluk ↑; duvar yakını ısınabilir | nüfuz yetersiz |
| Seyreltme sırasını çevresel kaydır (`delik_kaydir`, `dtheta` / `dtheta_adim`) | paket açısına hava gelir, OTDF ↓ | başka açıda boşluk açılabilir | jet arası boşluk, ıskalayan dilim |
| Seyreltme sırasını yukarı akışa al (`delik_kaydir`, `dx` < 0) | karışma boyu ↑, OTDF ↓ | ikincil bölge kısalır → CO ↑ | karışma boyu kısa |
| Zayıf tarafın (dış ya da iç) çapını büyüt, güçlü tarafı küçült | nüfuzlar dengelenir, RTDF ↓ | sıcak nokta öbür tarafa geçebilir | dengesiz |
| Toplam açıklık alanını küçült | `liner_dp_%` ↑, J ↑, nüfuz ↑ | kayıp ↑ (yakıt tüketimi) | `kayip_dusuk` |
| Havayı ikincilden seyreltmeye kaydır | seyreltme debisi ↑ | PZ/ikincil sıcaklığı ve NOx eğilimi ↑, liner | paket zengin |
| Geç yanmayı gider (`yanma-verimi-co`, `birincil-bolge-ve-hava-dagilimi`) | sıcak gaz kaynağı küçülür | — | geç yanma |

1D ön kontrol: `aerojet_ister_analiz` → `PF`, `dPL_P3`; delik çapı revizyonu `aerojet_revizyon`, sıra kaydırma
`delik_kaydir` (dosya yazar: onaydan sonra, yeni revizyon numarasıyla). 1D `PF` korelasyondur; CFD ile doğrulanır.

### Doğrulama ölçüsü
- `h09.PF` ≤ 0.25 ve `h09.güvenilir` evet.
- Seyreltme `nüfuz/kanal` 0.35–0.5; dış ve iç değerler birbirine yakın.
- `sicak_paket`: `jet_arasi_min` ≥ 0.5, `zengin_paket` ≤ 1.1, `duvar_r_yildiz_cikis` 0.15–0.85.
- Bozulmaması gerekenler: `h02.liner_dp_%`, `h09.yanma_verimi_%`, `liner` → `maks_K`.
