---
name: aj-a-isterler-ve-dogrul-isterler-hucresi
description: "İsterler ve doğrulama: İsterler hücresi. Workbench İsterler hücresinde ister kayıtlarını yönetme, uygunluk raporu alma ve projeyi güncelleme ya da kaydetme öncesinde validate_project ile doğrulama."
---

# İsterler ve doğrulama — İsterler hücresi

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-isterler-ve-dogrul-amac`, `aj-a-isterler-ve-dogrul-araclar-workbench`, `aj-a-isterler-ve-dogrul-dogrulama-araclari`, `aj-a-isterler-ve-dogrul-yontem`, `aj-a-isterler-ve-dogrul-kaydetme-oncesi-ko`.

- Şablon `requirements` (grup Tasarım Araçları). Bağ kuralı: `requirements → swirler_design`. Bir İsterler hücresi
  birden çok aracı besler; bir araç en çok bir İsterler hücresinden beslenir.
- Sağlanma durumu (✓ / ✗ / ölçülmedi) bağlı aracın ölçtüğü niceliklerden toplanır. Katalogda olmayan nicelik
  tabloda tutulur ama "bu araçta ölçülmüyor" görünür.
- Yanma odası CFD isterleri (basınç kaybı, pattern factor, yanma verimi, duvar sıcaklığı) bu hücrede
  ÖLÇÜLMEZ: kayıt ve izlenebilirlik için yazılabilir; sağlanma kararı `olc` çıktısından ve kök neden skill'inden
  gelir.
- İster ihlali hücreyi başarısız yapmaz; geçersiz kayıt (nicelik / sınır eksik, alt > üst, yinelenen kimlik)
  hücreyi `attention` yapar.
- Etkin isterin sınırı girdi parametresi olur (anahtar `IST-001:sinir`, `:alt`, `:ust`); çıktılar `n_ok`, `n_viol`.

### İster kaydı
```json
{"id": "IST-001", "tanim": "En büyük dış çap", "nicelik": "D_max", "tur": "max",
 "sinir": 50.0, "alt": null, "ust": null, "birim": "mm", "etkin": true,
 "kaynak": "<belge ve bölüm>", "gerekce": "<neden>", "not": ""}
```
`tur`: `max` | `min` | `aralik` (aralıkta `alt` ve `ust`).
