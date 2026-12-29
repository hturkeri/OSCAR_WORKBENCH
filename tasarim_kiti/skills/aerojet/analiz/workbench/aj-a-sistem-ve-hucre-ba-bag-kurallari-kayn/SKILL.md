---
name: aj-a-sistem-ve-hucre-ba-bag-kurallari-kayn
description: "Sistem ekleme ve hücre bağlama: Bağ kuralları (kaynak → hedef). MiHAD Workbench şemasına sistem ekleme, hücreleri paylaşım, veri aktarımı ya da dx bağıyla bağlama ve hücre ayarlarını yazma."
---

# Sistem ekleme ve hücre bağlama — Bağ kuralları (kaynak → hedef)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-sistem-ve-hucre-ba-amac`, `aj-a-sistem-ve-hucre-ba-yontem`, `aj-a-sistem-ve-hucre-ba-hucre-ayarlari-bel`, `aj-a-sistem-ve-hucre-ba-onay-gerektiren`, `aj-a-sistem-ve-hucre-ba-sik-hatalar`.

| Kaynak | Hedef |
|---|---|
| `geometry` | `geometry`, `mesh` |
| `external_data` | `geometry`, `mesh`, `setup` |
| `mesh` | `mesh`, `setup` |
| `setup` | `setup`, `solution` |
| `solution` | `solution`, `results` |
| `results` | `results` |
| `swirler_design` | `geometry` |
| `requirements` | `swirler_design` |
| `PARAMS` | `doe`, `optimization` (yalnız `dx`) |

- **Paylaşım (`share`)**: hedef SİSTEM kaynağın hücresini ortak kullanır. Yalnız aynı tip (Geometri, Ağ, Kurulum,
  Çözüm); paylaşan sistemde en az bir kendi hücresi kalmalı.
- **Aktarım (`transfer`)**: kaynağın çıktısı hedef hücrenin girdisi olur.
- Çok kaynaklı hücreler: `setup`, `results`. Diğerleri tek kaynaklıdır (sistemdeki önceki hücre de kaynak sayılır).
- `solution → solution` bağı önceki çözümü başlangıç alanı yapar (`init_source`).
- Dış Veri dosya türleri: `.step` → Geometri, Ağ; `.msh` ve polyMesh / OpenFOAM vaka klasörü (`foam_case`) → Ağ,
  Kurulum.
