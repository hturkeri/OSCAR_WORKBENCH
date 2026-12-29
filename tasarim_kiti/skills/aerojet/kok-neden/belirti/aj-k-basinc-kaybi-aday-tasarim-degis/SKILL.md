---
name: aj-k-basinc-kaybi-aday-tasarim-degis
description: "Basınç kaybı: yüksek ya da düşük: Aday tasarım değişiklikleri. Yanma odası basınç kaybı hedefin üstünde ya da liner basınç düşümü gereğinden düşük çıktığında kaybın nerede oluştuğunu (toplam etkin alan, düşük C_d'li sıra, swirler, yanma kaynaklı kayıp) ayırır ve alan değişikliğini kayıp–nüfuz ödünle"
---

# Basınç kaybı: yüksek ya da düşük — Aday tasarım değişiklikleri

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-basinc-kaybi-belirti-tanimi`, `aj-k-basinc-kaybi-kanit-tablosu`, `aj-k-basinc-kaybi-fiziksel-mekanizma`, `aj-k-basinc-kaybi-sik-akil-yurutme-h`, `aj-k-basinc-kaybi-kisa-ornek-ogretic`.

| Değişiklik | Beklenen yön | Yan etki / ödünleşim |
|---|---|---|
| En düşük C_d'li ya da en küçük sıranın çapını büyüt | ΣC_d·A ↑, kayıp ↓ | o sıranın payı ↑, ötekiler ↓; nüfuz ↓; OTDF izlenir |
| Bütün delikleri aynı oranda büyüt (`aerojet_revizyon`, `dP_liner_over_P3_target` ile) | kayıp ↓, paylar yaklaşık korunur | bütün jetlerde J ↓ |
| Swirler uç yarıçapını büyüt (göbek sabit) | swirler payı ↑, kayıp ↓ | PZ fakirleşir |
| Düşük C_d'li sırayı dalmış deliğe çevir / anülüsü genişlet | C_d ↑, kayıp ↓ | imalat; soğuk taraf taşınımı ↓ |
| Açıklık alanlarını küçült (özellikle seyreltme) | liner_dp ↑, nüfuz ↑, OTDF ↓ | kayıp ↑; soğuk akış hedefini aşma |
| Liner dışı kaybı azalt (difüzör/anülüs geometrisi) | toplam kayıp ↓, liner_dp korunur | geometri işi büyük; ayrı tur |

Büyüklük: `aerojet_ister_analiz(degisiklikler={"dP_liner_over_P3_target": ...})` ile 1D etkisini oku;
`aerojet_revizyon(degisiklikler, revizyon)` çapları ölçekleyip yeni revizyon yazar (`olcek_birincil`, `olcek_genel`,
`degisen_delikler`, `sonra_analiz`). Dosya yazan araçlar öğrenci onayından sonra çağrılır. Sonuç 1D tahmindir.

### Doğrulama ölçüsü
- Yüksek kayıpta: `h02.statik_kayıp_%` ≤ 5 (soğuk), `h01` payları hedefte (swirler 22–27),
  seyreltme `nüfuz/kanal` ≥ 0.35 kalmalı.
- Düşük kayıpta: `h02.liner_dp_%` ~3–4, `nüfuz/kanal` 0.35–0.5, reaktifte `h09.PF` ≤ 0.25; soğuk kayıp %5'i aşmamalı.
