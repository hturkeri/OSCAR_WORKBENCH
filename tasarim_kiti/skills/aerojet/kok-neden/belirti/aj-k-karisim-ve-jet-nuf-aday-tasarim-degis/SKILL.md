---
name: aj-k-karisim-ve-jet-nuf-aday-tasarim-degis
description: "Jet nüfuzu, delik akış katsayısı (C_d) ve karışım: Aday tasarım değişiklikleri. Delik jetleri yeterince ya da aşırı nüfuz ettiğinde, bir sıradan beklenenden az hava geçtiğinde (düşük C_d) ya da karışım zayıf kaldığında nedenini momentum akısı oranı, delik çapı/sayısı, anülüs akışı ve liner basınç dü"
---

# Jet nüfuzu, delik akış katsayısı (C_d) ve karışım — Aday tasarım değişiklikleri

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-karisim-ve-jet-nuf-belirti-tanimi`, `aj-k-karisim-ve-jet-nuf-kanit-tablosu`, `aj-k-karisim-ve-jet-nuf-fiziksel-mekanizma`, `aj-k-karisim-ve-jet-nuf-sik-akil-yurutme-h`, `aj-k-karisim-ve-jet-nuf-kisa-ornek-ogretic`.

| Değişiklik | Beklenen yön | Yan etki / ödünleşim |
|---|---|---|
| Aynı alanla delik sayısını azalt, çapı büyüt | nüfuz ↑ | jet arası boşluk ↑; duvar yakını karışım ↓ |
| Aynı alanla delik sayısını artır, çapı küçült | nüfuz ↓, örtü sıklaşır | merkez sıcak kalabilir; imalat alt çap sınırı |
| Toplam açıklık alanını küçült | liner_dp ↑, J ↑, bütün nüfuzlar ↑ | kayıp ↑ |
| Zayıf tarafın çapını büyüt, güçlü tarafı küçült | dış/iç denge | paylar kayar; sıcak nokta taraf değiştirebilir |
| Sırayı çevresel kaydır (`delik_kaydir`, `dtheta_adim` 0.5 = eskilerin arası) | karşılıklı sıralar kaydırılmış olur, boşluk kapanır | en iyi C değeri değişir; çakışma uyarısına bak |
| Sırayı eksenel kaydır (`delik_kaydir`, `dx`) | karışma boyu / bölge hacmi değişir | komşu bölgenin süresi değişir |
| Dalmış (plunged) delik | C_d ↑, giriş dikleşir, nüfuz ↑ | imalat; yerel ısıl gerilme |
| Anülüs kesitini büyüt | anülüs hızı ↓, C_d ↑ | soğuk taraf taşınımı ↓ → metal ↑; çap/ağırlık |
| Düşük C_d'yi çapla telafi et (geçici) | pay hedefe gelir | liner_dp ↓; kök neden kalır |

Önce `delik_siralari` ve `kurallar` ile zorunlu geometri kurallarını (delik uzaklıkları) denetle. `delik_kaydir`
ve `aerojet_revizyon` dosya yazar: öğrenci onayından sonra, yeni revizyon numarasıyla; dönen `uyarilar` ve
`cakisma_mm` alanlarını oku. 1D sonucu (`sonra_analiz`) tahmindir; nüfuz CFD'de (h10) doğrulanır.

### Doğrulama ölçüsü
İlgili sıralarda `nüfuz/kanal` 0.35–0.5; dış ve iç değerler yakın; `Cd` ≥ 0.55; `pay_%` hedefte;
`h02.liner_dp_%` ~3–4; üst belirtinin ölçüsü (`h09.PF`, `EI_CO_g_kg`, `maks_K`) iyileşmiş.
