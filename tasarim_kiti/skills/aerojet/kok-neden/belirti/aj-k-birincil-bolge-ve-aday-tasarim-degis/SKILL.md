---
name: aj-k-birincil-bolge-ve-aday-tasarim-degis
description: "Birincil bölge (PZ) karışım oranı ve hava dağılımı: Aday tasarım değişiklikleri. Swirler payı, birincil bölge karışım oranı (φ) ya da bölgelere hava dağılımı hedefte olmadığında nedenini (swirler etkin alanı, birincil jetlerin geri dönen payı, dış/iç dengesizliği, kubbe akışı) bulur ve alan ya da ka"
---

# Birincil bölge (PZ) karışım oranı ve hava dağılımı — Aday tasarım değişiklikleri

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-birincil-bolge-ve-altin-kural-yon`, `aj-k-birincil-bolge-ve-belirti-tanimi`, `aj-k-birincil-bolge-ve-kanit-tablosu`, `aj-k-birincil-bolge-ve-fiziksel-mekanizma`, `aj-k-birincil-bolge-ve-sik-akil-yurutme-h`, `aj-k-birincil-bolge-ve-kisa-ornek-ogretic`.

| Değişiklik | Beklenen yön | Yan etki / ödünleşim |
|---|---|---|
| Swirler uç yarıçapını büyüt (göbek yarıçapı sabit — zorunlu kural) | swirler payı ↑, **PZ φ ↓ (fakirleşir)** | kayıp ↓, öteki paylar ↓; LBO payı ↓ |
| Swirler uç yarıçapını küçült | swirler payı ↓, **PZ φ ↑ (zenginleşir)** | kayıp ↑; CO/is, ışınım ↑ |
| Kanat açısını artır | S ↑, geri akış ↑ | swirler C_d ve payı ↓, kanala geri akış riski |
| Kanat açısını azalt | S ↓, swirler payı ↑ | CRZ zayıflar |
| Birinci sıra delik alanını büyüt | PZ'ye dönen hava ↑, PZ φ ↓ | ikincil/seyreltme payı ↓; kayıp ↓ |
| Birinci sıra delik alanını küçült | PZ φ ↑ | CO için hava azalır; kayıp ↑ |
| Birinci sırayı aşağı akışa al (`delik_kaydir`, `dx` > 0) | geri dönen pay ↓, PZ hacmi ↑ | zorunlu en az uzaklık kuralı sağlanmalı; ikincil bölge kısalır |
| Dış/iç çapları dengele | paylar dengelenir | OTDF dengesi değişir |

Büyüklük hesabı araçtan:
- `hava_dagilimi(kayit, hedef_pz_hava=<%>)` → `tasarim.pz_hava`: `PZye_giren_hava_%`, `ayarlanan_siralar`,
  `alan_orani`, `cap_orani`. Doğrusal ilk tahmindir (aynı ΔP ve C_d, geri dönüş payı sabit); `alan_orani` 0.5–2
  dışındaysa tek sırayla ulaşılamaz — swirler ya da ikinci sıra da değişmelidir.
- `hava_dagilimi(kayit, hedef_swirl=<S>)` → `tasarim.swirl.tan_kanat_acisi_orani`.
- 1D: `aerojet_ister_analiz` → `phi_pz`, `delikler_mm`; revizyon `aerojet_revizyon`, sıra kaydırma `delik_kaydir`
  (dosya yazar; onaydan sonra).

### Doğrulama ölçüsü
`h01.swirler_payı_%` 22–27; `hava_dagilimi` → `bolgeler[PZ].fi` hedef aralıkta; `h03.S_x-2` ≥ 0.6;
reaktifte `h06` alev birincil bölgede; `h02.statik_kayıp_%` hedefte. Önce–sonra: `karsilastir`.
