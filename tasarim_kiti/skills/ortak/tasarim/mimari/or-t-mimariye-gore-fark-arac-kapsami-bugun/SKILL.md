---
name: or-t-mimariye-gore-fark-arac-kapsami-bugun
description: "Mimariye göre farklar: Araç kapsamı (bugünkü durum). Yanma odası düz akışlı annular değilse (ters akışlı annular turboşaft, can, can-annular, mikro turbojet, endüstriyel) boyutlandırma adımlarının nasıl değiştiğini ve hangi araçların geçerli olmadığını öğrenmek için kullan."
---

# Mimariye göre farklar — Araç kapsamı (bugünkü durum)

Mimari: ortak · Grup: tasarim / mimari. Aynı konunun diğer parçaları: `or-t-mimariye-gore-fark-amac`, `or-t-mimariye-gore-fark-mimari-basina-fark`, `or-t-mimariye-gore-fark-adimlar`, `or-t-mimariye-gore-fark-sik-yapilan-hatala`, `or-t-mimariye-gore-fark-fiziksel-yon-hatir`, `or-t-mimariye-gore-fark-ornek-girdiler-yer`.

| Araç / kod | Düz annular | Ters akışlı annular | Can | Can-annular |
|---|---|---|---|---|
| `stokiyometrik_far`, `far_hesapla`, `alev_sicakligi` | geçerli | geçerli | geçerli | geçerli |
| `referans_alani` (PLF girdiyle) | geçerli | geçerli (PLF **doğrulanmalı**) | geçerli (PLF 37) | geçerli (PLF 28) |
| `theta_parametresi` | D_ref = halka yüksekliği | D_ref = halka yüksekliği | D_ref = kasa çapı | D_ref = can kasa çapı, debi can başına |
| `hava_dagilimi` | geçerli | geçerli | geçerli | geçerli (can başına) |
| `delik_cd` | geçerli | geçerli (anülüs debisi yönüne dikkat) | geçerli | geçerli |
| `swirler_boyutu` | geçerli | geçerli (eksenel swirler ise) | geçerli | geçerli |
| `pattern_factor` | A annular | A **doğrulanmalı** | A tubular | A tubo-annular; geçiş kanalı etkisi yok |
| `yanma_odasi_tasarla`, `python -m combustor run` | geçerli | **desteklenmez** | **desteklenmez** | **desteklenmez** |
| `python -m combustor analyze` / `tune`, `mitcad_io` | geçerli | **desteklenmez** (x ekseninde tek yönlü düz akış varsayımı) | **desteklenmez** | **desteklenmez** |

`correlations.json` içinde can ve can-annular için PLF ve PF sabitleri bulunur, ama `sizing.size_annular` yalnız
annular geometri üretir. Genişletme noktası: `aero/sizing.py` içine `size_annular` benzeri işlevler (`docs/mimari.md`).

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
