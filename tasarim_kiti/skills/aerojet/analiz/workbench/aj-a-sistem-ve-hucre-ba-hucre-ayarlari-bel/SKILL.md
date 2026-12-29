---
name: aj-a-sistem-ve-hucre-ba-hucre-ayarlari-bel
description: "Sistem ekleme ve hücre bağlama: Hücre ayarları (belgelenmiş örnek anahtarlar). MiHAD Workbench şemasına sistem ekleme, hücreleri paylaşım, veri aktarımı ya da dx bağıyla bağlama ve hücre ayarlarını yazma."
---

# Sistem ekleme ve hücre bağlama — Hücre ayarları (belgelenmiş örnek anahtarlar)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-sistem-ve-hucre-ba-amac`, `aj-a-sistem-ve-hucre-ba-bag-kurallari-kayn`, `aj-a-sistem-ve-hucre-ba-yontem`, `aj-a-sistem-ve-hucre-ba-onay-gerektiren`, `aj-a-sistem-ve-hucre-ba-sik-hatalar`.

- Çözüm: `run_mode` (`serial` | `parallel` | `hpc`), `nprocs`, `iterations`,
  `init_source` (`auto` | `self` | `linked` | `none`), `init_geometry_follow` (`auto` | `off`).
- Ağ: `yerel_yeniden_ag` (`kapali` | `otomatik`), `yerel_bolge_eksen`, `yerel_bolge_konumlar`.
- MitCad Geometri: `overrides` (parametre değerleri), `step_schema`.
- Başka anahtar yazmadan önce `get_cell(cell, include=["settings","available_parameters"])` ya da
  mihad-canli `settings_catalog(cell=...)` ile adını doğrula.
- Canlı pencerede çalıştırma konumu: mihad-canli `run_location_set(cell, run_mode, nprocs)`.
