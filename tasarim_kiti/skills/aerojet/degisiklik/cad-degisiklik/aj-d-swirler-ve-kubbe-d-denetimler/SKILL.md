---
name: aj-d-swirler-ve-kubbe-d-denetimler
description: "Swirler ve kubbe değişikliği: Denetimler. Swirler kanat açısı/sayısı, göbek ve uç yarıçapı, örtü (shroud) ölçüleri ile kubbe ve alev tüpü ana ölçülerini (Dome_*, FT_l, FT_r_*) MitCad'de tek tek değiştirir, kanat/dolgu özelliklerinin ve akış hacminin bozulmadığını doğrular."
---

# Swirler ve kubbe değişikliği — Denetimler

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-swirler-ve-kubbe-d-amac`, `aj-d-swirler-ve-kubbe-d-parametreler-r02`, `aj-d-swirler-ve-kubbe-d-adimlar`, `aj-d-swirler-ve-kubbe-d-sik-yapilan-hatala`, `aj-d-swirler-ve-kubbe-d-ornek-ornektir`.

- `SW_r_hub < SW_r_tip`; kanat yüksekliği sıfıra yaklaşmamalı.
- `SW_Vane_N` değişince dairesel çoğaltma adedi ve dolgu kenarları değişir: `Fillet*` durumuna bak.
- Kubbe yüksekliği/açısı değişince OL1/IL1 (kubbeye en yakın sıralar) kubbe ucuna mesafe ve büküm mesafesi
  kurallarını yeniden denetle.
- `FT_l` değişince: delik `_x` değerleri kubbe ön yüzünden ölçülür ve kendiliğinden kaymaz; son sıralar çıkış
  ucuna yaklaşabilir ya da liner dışında kalabilir. NGV hizası ve eksenel kayma payı da değişir.
- `FT_r_OL` / `FT_r_IL` değişince anülüs boşlukları, çevresel delik adımı ve swirler–kubbe boşluğu değişir.
- `FT_OL_div_angle` büyürse çıkış bölgesindeki sıralar eğik yüzeye düşer (eğim ≤ 10° kuralı).
- Swirler etkin alanı değişti → hava dağılımı ve ΔP değişir: sayıyı `analyze` çıktısından al.

### Onay gerektiren adımlar
- Her `set_parameter` / `mitcad_parametre_ayarla`, `undo`, kaydetme, dışa aktarma.
- Sektör açısı, enjektör sayısı ya da sketch geometrisi düzenleme: ayrıca kullanıcıya danış.
