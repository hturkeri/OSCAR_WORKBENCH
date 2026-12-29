---
name: or-t-mimariye-gore-fark-ornek-girdiler-yer
description: "Mimariye göre farklar: Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula). Yanma odası düz akışlı annular değilse (ters akışlı annular turboşaft, can, can-annular, mikro turbojet, endüstriyel) boyutlandırma adımlarının nasıl değiştiğini ve hangi araçla"
---

# Mimariye göre farklar — Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula)

Mimari: ortak · Grup: tasarim / mimari. Aynı konunun diğer parçaları: `or-t-mimariye-gore-fark-amac`, `or-t-mimariye-gore-fark-arac-kapsami-bugun`, `or-t-mimariye-gore-fark-mimari-basina-fark`, `or-t-mimariye-gore-fark-adimlar`, `or-t-mimariye-gore-fark-sik-yapilan-hatala`, `or-t-mimariye-gore-fark-fiziksel-yon-hatir`.

Aynı tasarım noktası (5,0 kg/s, 700 K, 1,2·10⁶ Pa, kayıp 0,05), yalnız PLF değişiyor:
| Mimari | Çağrı | A_ref |
|---|---|---|
| Annular | `referans_alani(..., PLF=20)` | 0,026414 m² |
| Can | `referans_alani(..., PLF=37)` | 0,035927 m² |

Yorum: can mimarisi aynı basınç kaybı için daha büyük referans alanı ister. Ters akışlı annular için bu depoda
doğrulanmış bir PLF yoktur; asistan değeri kullanıcıdan ister.

### Kaynak ailesi
Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 1 (mimari türleri) ve 4; Mellor (ed.), *Design of Modern Turbine
Combustors* (1990); Melconian & Modak (1985).
