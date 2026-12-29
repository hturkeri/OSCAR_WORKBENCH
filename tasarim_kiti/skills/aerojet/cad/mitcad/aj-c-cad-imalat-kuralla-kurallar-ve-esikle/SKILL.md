---
name: aj-c-cad-imalat-kuralla-kurallar-ve-esikle
description: "CAD / imalat kuralları: Kurallar ve eşikler. Yanma odası CAD/imalat tasarım kurallarını (en küçük cidar, delik çapı ve d/t, delikler arası köprü, delik–büküm ve uç mesafesi, eğik yüzeye delik, büküm yarıçapı, anülüs boşluğu, NGV örtme, ısıl uzama, sektör simetrisi) model üzerinde denetler ve ihlalle"
---

# CAD / imalat kuralları — Kurallar ve eşikler

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-cad-imalat-kuralla-amac`, `aj-c-cad-imalat-kuralla-adimlar`, `aj-c-cad-imalat-kuralla-denetimler`, `aj-c-cad-imalat-kuralla-sik-yapilan-hatala`, `aj-c-cad-imalat-kuralla-ornek-ornektir`.

Eşik değerleri "doğrulanmalı" niteliğindedir; şirket/imalatçı standardına göre değişir. Raporda bunu belirt.

| Kural | Eşik | Önem | Düzelten parametre |
|---|---|---|---|
| Liner cidar kalınlığı | ≥ 0.8 mm | hata | liner kalınlığı (FT sketch) |
| Delik çapı | ≥ 1.0 mm | uyarı | `_d` |
| d / t | ≥ 1.0 | uyarı | `_d` (altı lazer/EDM) |
| Çevresel köprü (s − d)/d | ≥ 1.0 | hata | `_d` küçült ya da `_N` azalt |
| Ardışık sıralar arası köprü / d (faz dahil) | ≥ 1.0 | uyarı | `_x`, `_theta` |
| Delik kenarı – büküm teğet noktası / d | ≥ 1.5 | uyarı | `_x` |
| Delik – kubbe/çıkış ucu | ≥ 3.0 mm | uyarı | `_x` |
| Delikteki yüzey eğimi | ≤ 10 deg | uyarı | `_x` (düz bölgeye al) |
| Büküm iç yarıçapı / t | ≥ 2.0 | uyarı | FT sketch yay yarıçapı |
| En dar anülüs (dış ve iç) | ≥ 3.0 mm | hata | `FT_r_OL`, `FT_r_IL`, kasa |
| Liner çıkışının NGV platformunu örtmesi | 0–3 mm | uyarı | `FT_r_exit`, `NGV_r_*` |
| Eksenel ısıl uzama farkı | ≤ kayma payı (varsayılan 1.0 mm) | hata | kayar bağlantı, `FT_l` |
| Sıcak durumda radyal boşluk | ≥ 1.0 mm | hata | anülüs |
| Swirler örtüsü – kubbe kenarı | ≥ 2.0 mm | uyarı | `SW_r_tip`, `Dome_*_h` |
| Sektör simetrisi | `N` mod enjektör sayısı = 0 | uyarı | `_N` |

s = delik merkezleri arası çevresel adım (delik x'indeki liner yarıçapından). Kasa metal sıcaklığı ≈ T3 + 30 K kabul edilir.

Elle bakılacaklar (kod ölçmez): swirler/ferrule yüzer radyal boşluğu, kaynak dikişi – delik mesafesi (≥ 3 t),
liner destek/pim ısıl serbestliği, yakıt nozulu – swirler hizası.
